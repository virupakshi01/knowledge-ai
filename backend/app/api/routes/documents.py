import uuid
from collections.abc import Iterator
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
from app.api.deps import CurrentUser, DbSession
from app.core.errors import AppError
from app.db.session import get_session_factory
from app.models import Document
from app.models.enums import DocumentVisibility
from app.schemas.document import DocumentRead
from app.services import documents as documents_service
from app.services.processing import process_document
from app.services.storage import CHUNK_SIZE, Storage, get_storage

router = APIRouter(prefix="/documents", tags=["documents"])

StorageDep = Annotated[Storage, Depends(get_storage)]
AIDep = Annotated[AIClient | None, Depends(get_ai_client)]
SessionFactoryDep = Annotated[sessionmaker[Session], Depends(get_session_factory)]


def schedule_processing(
    background: BackgroundTasks,
    document: Document,
    session_factory: sessionmaker[Session],
    storage: Storage,
    ai: AIClient | None,
) -> None:
    """Queue the AI summary to run after the response is sent. Skipped when AI is off."""
    if ai is not None:
        background.add_task(
            process_document,
            document.id,
            session_factory=session_factory,
            storage=storage,
            ai=ai,
        )


@router.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
def upload_document(
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
    ai: AIDep,
    session_factory: SessionFactoryDep,
    background: BackgroundTasks,
    file: Annotated[UploadFile, File(description="PDF, TXT, MD or DOCX")],
    title: Annotated[str | None, Form(max_length=300)] = None,
    visibility: Annotated[DocumentVisibility, Form()] = DocumentVisibility.ALL_STAFF,
    department_id: Annotated[uuid.UUID | None, Form()] = None,
) -> Document:
    """Upload a file (multipart form). Admins only. The AI summary is added in the background."""
    document = documents_service.upload_document(
        db,
        storage,
        user,
        file=file.file,
        filename=file.filename,
        title=title,
        visibility=visibility,
        department_id=department_id,
    )
    schedule_processing(background, document, session_factory, storage, ai)
    return document


@router.get("", response_model=list[DocumentRead])
def list_documents(user: CurrentUser, db: DbSession) -> list[Document]:
    """Documents the current user is allowed to see."""
    return documents_service.list_documents(db, user)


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
    storage: StorageDep,
    ai: AIDep,
    session_factory: SessionFactoryDep,
    background: BackgroundTasks,
    file: Annotated[UploadFile, File()],
) -> Document:
    """Upload a new version of the file. Bumps `version` and re-runs the AI summary."""
    document = documents_service.replace_file(
        db, storage, user, document_id, file=file.file, filename=file.filename
    )
    schedule_processing(background, document, session_factory, storage, ai)
    return document


@router.post(
    "/{document_id}/process", response_model=DocumentRead, status_code=status.HTTP_202_ACCEPTED
)
def reprocess_document(
    document_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
    ai: AIDep,
    session_factory: SessionFactoryDep,
    background: BackgroundTasks,
) -> Document:
    """Run the AI summary again, e.g. after a failure. 202 = accepted, runs in the background."""
    document = documents_service.get_manageable_document(db, user, document_id)
    if ai is None:
        raise AppError("AI processing is turned off")
    schedule_processing(background, document, session_factory, storage, ai)
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: StorageDep
) -> Response:
    documents_service.delete_document(db, storage, user, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
