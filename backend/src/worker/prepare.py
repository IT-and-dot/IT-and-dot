from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import logging
import sys

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import session_factory
from ..llm.chat import ModelConfigurationError, ModelTemporarilyUnavailable
from ..llm.claims import SYSTEM_PROMPT, ClaimExtractor, ExtractedClaim
from ..models.claim import Claim
from ..models.document import Document, DocumentFileFormat
from ..models.fragment import DocumentFragment
from ..models.processing_job import JobStatus, PreparationCheckpoint
from ..parser.docx import docx_fragments
from ..parser.fragments import Fragment, ParseError
from ..parser.pdf import pdf_fragments
from ..parser.text import markdown_fragments, txt_fragments
from ..repositories.processing_jobs import Attempt, running_attempt
from ..storage.s3 import storage

logger = logging.getLogger(__name__)
PARSE = {
    DocumentFileFormat.txt: txt_fragments,
    DocumentFileFormat.md: markdown_fragments,
    DocumentFileFormat.pdf: pdf_fragments,
    DocumentFileFormat.docx: docx_fragments,
}


@dataclass(frozen=True)
class PreparedFragment:
    fragment: DocumentFragment
    claims: list[ExtractedClaim]
    overlap: int


def fragment_fingerprint(fragment: Fragment, extractor: ClaimExtractor | None) -> str:
    model = (extractor.chat.base_url, extractor.model_ref, SYSTEM_PROMPT) if extractor and fragment.text else None
    image_digest = sha256(fragment.image).hexdigest() if fragment.image is not None else None
    return sha256(json.dumps([model, fragment.text, image_digest]).encode()).hexdigest()


def image_key(document: Document, ordinal: int, fingerprint: str, fragment: Fragment) -> str | None:
    if fragment.image is None:
        return None
    return f"projects/{document.project_id}/fragments/{document.id}/prepared/{ordinal}-{fingerprint}.png"


def build_fragment(
    document: Document, ordinal: int, fragment: Fragment, key: str | None, claims: list[ExtractedClaim]
) -> PreparedFragment:
    row = DocumentFragment(
        document_id=document.id, ordinal=ordinal, kind=fragment.kind,
        section_label=fragment.section, page_number=fragment.page,
        line_start=fragment.line_start, line_end=fragment.line_end,
        source_text=fragment.text, image_s3_key=key, page_region=fragment.region,
    )
    return PreparedFragment(row, claims, fragment.overlap)


def persist_fragments(session: Session, prepared: list[PreparedFragment]) -> None:
    session.add_all(item.fragment for item in prepared)
    session.flush()
    previous_claims: list[tuple[ExtractedClaim, Claim]] = []
    for item in prepared:
        text = item.fragment.source_text or ""
        shared, new_text = text[:item.overlap], text[item.overlap:]
        current_claims: list[tuple[ExtractedClaim, Claim]] = []
        for claim in item.claims:
            duplicate = None
            if claim.quote in shared and claim.quote not in new_text:
                body = claim.model_dump(exclude={"conditions"})
                duplicate = next(((prior, row) for prior, row in previous_claims
                                  if prior.model_dump(exclude={"conditions"}) == body
                                  and (not prior.conditions or not claim.conditions
                                       or prior.conditions == claim.conditions)), None)
            if duplicate is not None:
                prior, row = duplicate
                if claim.conditions and not prior.conditions:
                    row.conditions = claim.conditions
                    row.fragment_id = item.fragment.id
                    prior = claim
                current_claims.append((prior, row))
                continue
            row = Claim(fragment_id=item.fragment.id, **claim.model_dump())
            session.add(row)
            current_claims.append((claim, row))
        previous_claims = current_claims


def prepare(attempt: Attempt) -> None:
    factory = session_factory()
    with factory() as session:
        job = running_attempt(session, attempt)
        if job is None:
            return
        document = session.get(Document, job.document_id)
        if document is None:
            raise ParseError("Исходный документ отсутствует.")
        session.expunge(document)
        checkpoints = {
            row.ordinal: (row.fingerprint, row.claims)
            for row in session.scalars(
                select(PreparationCheckpoint).where(PreparationCheckpoint.job_id == job.id)
            )
        }

    original = storage().get(document.s3_object_key)
    try:
        data = original.body.read()
    finally:
        original.body.close()

    extractor = None
    fragments = []
    for ordinal, fragment in enumerate(PARSE[document.file_format](data), start=1):
        if fragment.text and extractor is None:
            extractor = ClaimExtractor()
        fingerprint = fragment_fingerprint(fragment, extractor)
        key = image_key(document, ordinal, fingerprint, fragment)
        checkpoint = checkpoints.get(ordinal)
        if checkpoint is not None and checkpoint[0] == fingerprint:
            claims = [ExtractedClaim.model_validate(claim) for claim in checkpoint[1]]
        else:
            try:
                claims = extractor.extract(fragment.text) if fragment.text and extractor is not None else []
            except ModelTemporarilyUnavailable:
                logger.warning("Model failed for document job %s, fragment %s", attempt.job_id, ordinal)
                raise
            if key is not None and fragment.image is not None:
                storage().put(key, BytesIO(fragment.image), len(fragment.image), "image/png")
            with factory.begin() as session:
                if running_attempt(session, attempt, lock=True) is None:
                    return
                session.merge(PreparationCheckpoint(
                    job_id=attempt.job_id, ordinal=ordinal, fingerprint=fingerprint,
                    claims=[claim.model_dump(mode="json") for claim in claims],
                ))
        fragments.append(build_fragment(document, ordinal, fragment, key, claims))
    if not fragments:
        raise ParseError("В документе не найдено текста или изображений.")

    with factory.begin() as session:
        job = running_attempt(session, attempt, lock=True)
        if job is None:
            return
        persist_fragments(session, fragments)
        session.execute(delete(PreparationCheckpoint).where(PreparationCheckpoint.job_id == attempt.job_id))
        job.model_ref = extractor.model_ref if extractor is not None else None
        job.status = JobStatus.succeeded
        job.finished_at = datetime.now(timezone.utc)
        job.last_error = None


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    attempt = Attempt(int(sys.argv[1]), int(sys.argv[2]))
    try:
        prepare(attempt)
    except ModelTemporarilyUnavailable as error:
        logger.warning("Model temporarily unavailable for document job %s (%s)", attempt.job_id, error)
        print(error.retry_after)
        return 5 if error.pause_queue else 6
    except ModelConfigurationError:
        logger.warning("Document preparation requires a configured model")
        return 3
    except (ParseError, UnicodeDecodeError) as error:
        logger.warning("Document preparation rejected job %s (%s)", attempt.job_id, type(error).__name__)
        return 2
    except Exception as error:
        # Provider and parser exceptions can include document text or response payloads.
        logger.error("Document preparation failed for job %s (%s)", attempt.job_id, type(error).__name__)
        return 1
    logger.info("Prepared document for job %s", attempt.job_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
