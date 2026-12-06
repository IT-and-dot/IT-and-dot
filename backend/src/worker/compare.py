from datetime import datetime, timezone
import logging
import sys

from sqlalchemy import select

from ..db import session_factory
from ..llm.chat import ModelConfigurationError, ModelTemporarilyUnavailable
from ..llm.comparison import MODEL_RULESET_VERSION, ModelComparator
from ..llm.hypotheses import HypothesisGenerator, Source
from ..models.comparison import Comparison, Finding, FindingEvidence, FindingOutcome, Severity
from ..models.fragment import DocumentFragment
from ..models.processing_job import JobStatus
from ..repositories.comparisons import comparison_claims, comparison_images
from ..repositories.processing_jobs import Attempt, running_attempt
from ..services.visual_comparison import visual_pairs

logger = logging.getLogger(__name__)


class ObsoleteComparison(ValueError):
    pass


def compare(attempt: Attempt) -> None:
    with session_factory().begin() as session:
        job = running_attempt(session, attempt, lock=True)
        if job is None:
            return
        comparison = session.get(Comparison, job.comparison_id)
        if comparison is None:
            raise ValueError("Comparison is unavailable")
        if comparison.ruleset_version != MODEL_RULESET_VERSION:
            raise ObsoleteComparison()

        claims = comparison_claims(session, comparison)
        claim_by_id = {claim.id: claim for claim, _ in claims}
        hypotheses = HypothesisGenerator()
        contexts: dict[int, tuple[str, tuple[str, ...]]] = {}

        def source(claim_id: int) -> Source:
            claim = claim_by_id[claim_id]
            if claim.fragment_id not in contexts:
                fragment = session.get(DocumentFragment, claim.fragment_id)
                if fragment is None:
                    return Source(claim.quote, claim.quote)
                neighbors = session.execute(
                    select(DocumentFragment.ordinal, DocumentFragment.source_text).where(
                        DocumentFragment.document_id == fragment.document_id,
                        DocumentFragment.ordinal.between(fragment.ordinal - 1, fragment.ordinal + 1),
                        DocumentFragment.ordinal != fragment.ordinal,
                        DocumentFragment.source_text.is_not(None),
                    ).order_by(DocumentFragment.ordinal)
                )
                nearby = tuple(
                    text[-400:] if ordinal < fragment.ordinal else text[:400]
                    for ordinal, text in neighbors
                    if text and text not in (fragment.source_text or "")
                )
                contexts[claim.fragment_id] = fragment.source_text or "", nearby
            text, nearby = contexts[claim.fragment_id]
            offset = text.find(claim.quote)
            excerpt = text[max(0, offset - 520):offset + len(claim.quote) + 520] if offset >= 0 else claim.quote
            return Source(claim.quote, excerpt, nearby)

        comparator = ModelComparator() if len({document.id for _, document in claims}) >= 2 else None
        results = comparator.compare(claims, comparison.analysis_date) if comparator else ()
        for result in results:
            hypothesis = None
            if result.outcome in (FindingOutcome.conflict, FindingOutcome.revision_changed) and hypotheses.available:
                hypothesis = hypotheses.generate(result.explanation, (source(result.left_id), source(result.right_id)))
            finding = Finding(
                comparison_id=comparison.id,
                kind=result.kind,
                outcome=result.outcome,
                severity=Severity.medium if result.outcome == FindingOutcome.conflict else None,
                rule_code="llm_comparison",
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
        job.model_ref = comparator.model_ref if comparator is not None else hypotheses.model_used
        job.finished_at = datetime.now(timezone.utc)
        job.last_error = None


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    attempt = Attempt(int(sys.argv[1]), int(sys.argv[2]), is_comparison=True)
    try:
        compare(attempt)
    except ModelTemporarilyUnavailable as error:
        logger.warning("Model temporarily unavailable for comparison job %s (%s)", attempt.job_id, error)
        print(error.retry_after)
        return 5 if error.pause_queue else 6
    except ObsoleteComparison:
        logger.info("Comparison %s uses an obsolete ruleset", attempt.job_id)
        return 4
    except ModelConfigurationError:
        logger.warning("Text comparison requires a configured model")
        return 3
    except Exception as error:
        logger.error("Comparison failed for job %s (%s)", attempt.job_id, type(error).__name__)
        return 1
    logger.info("Finished comparison for job %s", attempt.job_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
