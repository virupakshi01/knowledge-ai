import uuid
from collections.abc import Iterator
from typing import Annotated, BinaryIO

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, DbSession
from app.models import Document
from app.models.enums import DocumentVisibility
from app.schemas.document import DocumentRead
from app.services import documents as documents_service
from app.services.storage import CHUNK_SIZE, Storage, get_storage

router = APIRouter(prefix="/documents", tags=["documents"])

StorageDep = Annotated[Storage, Depends(get_storage)]


@router.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
def upload_document(
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
    file: Annotated[
        UploadFile,
        File(
            description="PDF, TXT, MD or DOCX",
        ),
    ],
    title: Annotated[str | None, Form(max_length=300)] = None,
    visibility: Annotated[DocumentVisibility, Form()] = DocumentVisibility.ALL_STAFF,
    department_id: Annotated[uuid.UUID | None, Form()] = None,
) -> Document:
    """Upload a file (multipart form) Admins only."""
    return documents_service.upload_document(
        db,
        storage,
        user,
        file=file.file,
        filename=file.filename,
        title=title,
        visibility=visibility,
        department_id=department_id,
    )


@router.get("", response_model=list[DocumentRead])
def list_docuement(user: CurrentUser, db: DbSession) -> list[DocumentRead]:
    return documents_service.list_documents(db, user)


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(document_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Document:
    return documents_service.get_visible_document(db, user, document_id)


@router.get("/{document_id}/download")
def download_document(
    document_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: StorageDep
) -> StreamingResponse:
    document = documents_service.get_visible_document(db, user, document_id)

    def chunks(handle: BinaryIO) -> Iterator[bytes]:
        with handle:
            while chunk := handle.read(CHUNK_SIZE):
                yield chunk

    return StreamingResponse(
        chunks(storage.open(document.storage_path)),
        media_type=document.content_type,
        headers={"content-Disposition": f'attachment; filename="{document.filename}"'},
    )


@router.put("/{document_id}/file", response_model=DocumentRead)
def replace_file(
    document_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
    file: Annotated[UploadFile, File()],
) -> Document:
    return documents_service.replace_file(
        db, storage, user, document_id, file=file.file, filename=file.filename
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: StorageDep
) -> Response:
    documents_service.delete_docuement(db, storage, user, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
