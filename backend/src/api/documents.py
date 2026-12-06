import logging
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Path, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, field_serializer
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from ..db import get_session
from ..models.document import Document, DocumentFileFormat
from ..models.processing_job import MODEL_WAIT_MESSAGE, JobStatus
from ..services import documents as service
from ..services.document_files import CONTENT_TYPES, InvalidDocument
from ..storage.s3 import StorageError, StoredObject, storage

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/projects/{project_id}/documents", tags=["documents"])
Identifier = Annotated[int, Path(ge=1, le=2**63 - 1)]
DatabaseSession = Annotated[Session, Depends(get_session, scope="function")]


class DocumentResponse(BaseModel):
    id: int
    title: str | None
    original_filename: str
    file_format: DocumentFileFormat
    uploaded_at: datetime
    status: JobStatus | None
    preparation_error: str | None = None
    waiting_for_model: bool = False

    @field_serializer("id")
    def serialize_id(self, value: int) -> str:
        return str(value)

    @classmethod
    def from_document(
        cls, document: Document, status: JobStatus | None, error: str | None = None
    ) -> "DocumentResponse":
        return cls(
            id=document.id,
            title=document.title,
            original_filename=document.original_filename,
            file_format=document.file_format,
            uploaded_at=document.uploaded_at,
            status=status,
            preparation_error=error if status == JobStatus.failed else None,
            waiting_for_model=status == JobStatus.queued and error == MODEL_WAIT_MESSAGE,
        )


@router.get("")
def list_documents(project_id: Identifier, session: DatabaseSession) -> list[DocumentResponse]:
    try:
        items = service.list_documents(session, project_id)
    except service.ProjectNotFound:
        raise HTTPException(404, "Проект не найден.") from None
    return [DocumentResponse.from_document(document, status, error) for document, status, error in items]


@router.post("", status_code=201)
def upload_document(
    project_id: Identifier, session: DatabaseSession, file: Annotated[UploadFile, File()]
) -> DocumentResponse:
    try:
        document, status = service.upload_document(session, project_id, file.filename, file.file)
    except InvalidDocument as error:
        raise HTTPException(error.status_code, str(error)) from None
    except service.ProjectNotFound:
        raise HTTPException(404, "Проект не найден.") from None
    except StorageError:
        logger.exception("Could not save an original for project %s", project_id)
        raise HTTPException(503, "Файловое хранилище недоступно.") from None
    return DocumentResponse.from_document(document, status)


def stream_object(stored: StoredObject) -> Iterator[bytes]:
    with closing(stored.body) as body:
        yield from body.iter_chunks(chunk_size=64 * 1024)


@router.get("/{document_id}/download")
def download_document(
    project_id: Identifier, document_id: Identifier, session: DatabaseSession
) -> StreamingResponse:
    document = service.find_document(session, project_id, document_id)
    if document is None:
        raise HTTPException(404, "Документ не найден в этом проекте.")
    try:
        stored = storage().get(document.s3_object_key)
    except StorageError:
        logger.exception("Could not load original for document %s", document_id)
        raise HTTPException(503, "Не удалось получить оригинал из хранилища.") from None
    return StreamingResponse(
        stream_object(stored),
        media_type=CONTENT_TYPES[document.file_format],
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.original_filename, safe='')}",
            "Content-Length": str(stored.size),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
        background=BackgroundTask(stored.body.close),
    )
