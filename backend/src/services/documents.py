import logging
from typing import BinaryIO
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..models.document import Document
from ..models.processing_job import JobStatus
from ..models.project import Project
from ..repositories import documents as repository
from ..storage.s3 import StorageError, storage
from .document_files import CONTENT_TYPES, inspect_file

logger = logging.getLogger(__name__)


class ProjectNotFound(LookupError):
    pass


def require_project(session: Session, project_id: int) -> None:
    if session.get(Project, project_id) is None:
        raise ProjectNotFound()


def list_documents(
    session: Session, project_id: int
) -> list[tuple[Document, JobStatus | None, str | None]]:
    require_project(session, project_id)
    return repository.list_documents(session, project_id)


def upload_document(
    session: Session, project_id: int, filename: str | None, stream: BinaryIO
) -> tuple[Document, JobStatus]:
    file = inspect_file(filename, stream)
    key = f"projects/{project_id}/originals/{uuid4().hex}.{file.format}"
    stored = False
    try:
        with session.begin():
            require_project(session, project_id)
            document = Document(
                project_id=project_id,
                original_filename=file.filename,
                file_format=file.format,
                s3_object_key=key,
            )
            job = repository.add_document_with_job(session, document)
            store = storage()
            try:
                store.put(key, stream, file.size, CONTENT_TYPES[file.format])
            except StorageError:
                store.discard_failed_upload(key)
                raise
            stored = True
        return document, job.status
    except SQLAlchemyError:
        if stored:
            # A lost connection can leave the result of COMMIT unknown.
            logger.exception("Could not confirm the DB commit for object %s", key)
        raise


def find_document(session: Session, project_id: int, document_id: int) -> Document | None:
    return repository.get_document(session, project_id, document_id)
