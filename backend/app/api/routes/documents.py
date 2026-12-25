import logging
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, BinaryIO

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from app.ai.client import AIClient, get_ai_client
from app.ai.embeddings import Embedder, get_embedder
from app.api.deps import CurrentUser, DbSession, OrgAdmin
from app.core.config import settings
from app.core.errors import AppError
from app.db.session import get_session_factory
from app.models import Document
from app.models.enums import DocumentVisibility
from app.schemas.document import DocumentRead, ReindexResult
from app.services import documents as documents_service
from app.services.processing import process_document
from app.services.storage import CHUNK_SIZE, Storage, get_storage
from app.worker import QueueUnavailable, enqueue_processing

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

StorageDep = Annotated[Storage, Depends(get_storage)]


@dataclass
class Processing:
    """Everything the background processing job needs, gathered by one dependency."""

    session_factory: sessionmaker[Session]
    storage: Storage
    ai: AIClient | None
    embedder: Embedder | None

    def schedule(self, background: BackgroundTasks, document: Document) -> None:
        """Start summary + search indexing. Skipped if AI is off.

        Normally the job goes to the Celery worker through Redis. If Redis is down, or
        BACKGROUND_JOBS=inline, it runs in this API process after the response instead,
        so an upload never fails just because the queue is unavailable.
        """
        if self.ai is None:
            return
        if settings.background_jobs == "celery":
            try:
                enqueue_processing(document.id)
                return
            except QueueUnavailable as exc:
                logger.warning("Queue unavailable (%s); processing %s in the API", exc, document.id)
        background.add_task(
            process_document,
            document.id,
            session_factory=self.session_factory,
            storage=self.storage,
            ai=self.ai,
            embedder=self.embedder,
        )


def get_processing(
    session_factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    storage: StorageDep,
    ai: Annotated[AIClient | None, Depends(get_ai_client)],
    embedder: Annotated[Embedder | None, Depends(get_embedder)],
) -> Processing:
    return Processing(session_factory, storage, ai, embedder)


ProcessingDep = Annotated[Processing, Depends(get_processing)]


@router.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
def upload_document(
    user: CurrentUser,
    db: DbSession,
    processing: ProcessingDep,
    background: BackgroundTasks,
    file: Annotated[UploadFile, File(description="PDF, TXT, MD or DOCX")],
    title: Annotated[str | None, Form(max_length=300)] = None,
    visibility: Annotated[DocumentVisibility, Form()] = DocumentVisibility.ALL_STAFF,
    department_id: Annotated[uuid.UUID | None, Form()] = None,
) -> Document:
    """Upload a file (multipart form). Admins only. Summary and indexing run in the background."""
    document = documents_service.upload_document(
        db,
        processing.storage,
        user,
        file=file.file,
        filename=file.filename,
        title=title,
        visibility=visibility,
        department_id=department_id,
    )
    processing.schedule(background, document)
    return document


@router.get("", response_model=list[DocumentRead])
def list_documents(user: CurrentUser, db: DbSession) -> list[Document]:
    """Documents the current user is allowed to see."""
    return documents_service.list_documents(db, user)


@router.post("/reindex", response_model=ReindexResult, status_code=status.HTTP_202_ACCEPTED)
def reindex_all(
    admin: OrgAdmin, db: DbSession, processing: ProcessingDep, background: BackgroundTasks
) -> ReindexResult:
    """Org admins: re-process every document in the organization (e.g. documents uploaded
    before search existed, or after changing the embedding model)."""
    if processing.ai is None:
        raise AppError("AI processing is turned off")
    documents = documents_service.list_documents(db, admin)
    for document in documents:
        processing.schedule(background, document)
    return ReindexResult(scheduled=len(documents))


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(document_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Document:
    return documents_service.get_visible_document(db, user, document_id)


@router.get("/{document_id}/download")
def download_document(
    document_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: StorageDep
) -> StreamingResponse:
    """Stream the file in chunks, so large files don't load into memory."""
    document = documents_service.get_visible_document(db, user, document_id)

    def chunks(handle: BinaryIO) -> Iterator[bytes]:
        with handle:
            while chunk := handle.read(CHUNK_SIZE):
                yield chunk

    return StreamingResponse(
        chunks(storage.open(document.storage_path)),
        media_type=document.content_type,
        headers={"Content-Disposition": f'attachment; filename="{document.filename}"'},
    )


@router.put("/{document_id}/file", response_model=DocumentRead)
def replace_file(
    document_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    processing: ProcessingDep,
    background: BackgroundTasks,
    file: Annotated[UploadFile, File()],
) -> Document:
    """Upload a new version. Bumps `version`, re-summarizes and re-indexes it."""
    document = documents_service.replace_file(
        db, processing.storage, user, document_id, file=file.file, filename=file.filename
    )
    processing.schedule(background, document)
    return document


@router.post(
    "/{document_id}/process", response_model=DocumentRead, status_code=status.HTTP_202_ACCEPTED
)
def reprocess_document(
    document_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    processing: ProcessingDep,
    background: BackgroundTasks,
) -> Document:
    """Run summary + indexing again, e.g. after a failure. 202 = runs in the background."""
    document = documents_service.get_manageable_document(db, user, document_id)
    if processing.ai is None:
        raise AppError("AI processing is turned off")
    processing.schedule(background, document)
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: StorageDep
) -> Response:
    documents_service.delete_document(db, storage, user, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
