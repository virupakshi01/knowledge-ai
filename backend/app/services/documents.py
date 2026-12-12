import re
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError, PermissionDeniedError, UnsupportedFileTypeError
from app.models import Department, Document, User
from app.models.enums import DocumentStatus, DocumentVisibility, UserRole
from app.services.storage import Storage

ALLOWED_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def safe_filename(name: str | None) -> str:
    base = Path(name or "file").name
    stem, ext = Path(base).stem, Path(base).suffix.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "file"
    return f"{stem[:100]}{ext}"


def content_type_for(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_TYPES:
        allowed = ", ".join(sorted(ALLOWED_TYPES))
        raise UnsupportedFileTypeError(f"File type '{ext or 'none'}' not allowed. Use: {allowed}")
    return ALLOWED_TYPES[ext]


def storage_key(organization_id: uuid.UUID, document_id: uuid.UUID, version: int, name: str) -> str:
    return f"{organization_id}/{document_id}/v{version}-{name}"


def max_upload_bytes() -> int:
    return get_settings().max_upload_mb * 1024 * 1024


def can_view(user: User, document: Document) -> bool:
    if document.organization_id != user.organization_id:
        return False
    if user.role == UserRole.ORG_ADMIN or document.visibility == DocumentVisibility.ALL_STAFF:
        return True
    return document.department_id is not None and document.department_id == user.department_id


def can_manage(user: User, document: Document) -> bool:
    if document.organization_id != user.organization_id:
        return False
    if user.role == UserRole.ORG_ADMIN:
        return True
    return (
        user.role == UserRole.DEPARTMENT_ADMIN
        and user.department_id is not None
        and document.department_id == user.department_id
    )


def get_visible_document(db: Session, user: User, document_id: uuid.UUID) -> Document:
    document = db.get(Document, document_id)
    if document is None or not can_view(user, document):
        raise NotFoundError("Document not found")
    return document


def get_manageable_document(db: Session, user: User, document_id: uuid.UUID) -> Document:
    document = get_visible_document(db, user, document_id)
    if not can_manage(user, document):
        raise PermissionDeniedError("You can't change this document")
    return document


def _resolve_department(
    db: Session,
    user: User,
    visibility: DocumentVisibility,
    department_id: uuid.UUID | None,
) -> uuid.UUID | None:
    if user.role == UserRole.EMPLOYEE:
        raise PermissionDeniedError("Only admins can upload documents")

    if user.role == UserRole.DEPARTMENT_ADMIN:
        if department_id is None:
            department_id = user.department_id
        if department_id is None or department_id != user.department_id:
            raise PermissionDeniedError("Department admins can only upload to their department")
    if department_id is not None:
        department = db.get(Department, department_id)
        if department is None or department.organization_id != user.organization_id:
            raise NotFoundError("Department not found")

    if visibility == DocumentVisibility.DEPARTMENT and department_id is None:
        raise AppError("department_id is required when visibility is 'department'")
    return department_id


def upload_document(
    db: Session,
    storage: Storage,
    user: User,
    *,
    file: BinaryIO,
    filename: str | None,
    title: str,
    visibility: DocumentVisibility,
    department_id: uuid.UUID | None,
) -> Document:
    department_id = _resolve_department(db, user, visibility, department_id)
    name = safe_filename(filename)
    content_type = content_type_for(name)

    document_id = uuid.uuid4()
    key = storage_key(user.organization_id, document_id, 1, name)
    size = storage.save(key, file, max_upload_bytes())

    document = Document(
        id=document_id,
        organization_id=user.organization_id,
        department_id=department_id,
        owner_id=user.id,
        title=(title or Path(name).stem)[:300],
        filename=name,
        content_type=content_type,
        size_bytes=size,
        storage_path=key,
        version=1,
        visibility=visibility,
        status=DocumentStatus.UPLOADED,
    )
    db.add(document)
    try:
        db.commit()
    except Exception:
        storage.delete(key)
        raise
    db.refresh(document)
    return document


def list_documents(db: Session, user: User) -> list[Document]:
    stmt = select(Document).where(Document.organization_id == user.organization_id)
    if user.role != UserRole.ORG_ADMIN:
        stmt = stmt.where(
            or_(
                Document.visibility == DocumentVisibility.ALL_STAFF,
                and_(
                    Document.visibility == DocumentVisibility.DEPARTMENT,
                    Document.department_id == user.department_id,
                ),
            )
        )
    return list(db.scalars(stmt.order_by(Document.updated_at.desc(), Document.title)))


def replace_file(
    db: Session,
    storage: Storage,
    user: User,
    document_id: uuid.UUID,
    *,
    file: BinaryIO,
    filename: str | None,
) -> Document:
    docuement = get_manageable_document(db, user, document_id)
    name = safe_filename(filename)
    content_type = content_type_for(name)

    new_version = docuement.version + 1
    new_key = storage_key(docuement.organization_id, docuement.id, new_version, name)
    size = storage.save(new_key, file, max_upload_bytes())
    old_key = docuement.storage_path

    docuement.filename = name
    docuement.content_type = content_type
    docuement.size_bytes = size
    docuement.storage_path = new_key
    docuement.version = new_version
    docuement.status = DocumentStatus.UPLOADED
    try:
        db.commit()
    except Exception:
        storage.delete(new_key)
        raise
    storage.delete(old_key)
    db.refresh(docuement)
    return docuement


def delete_docuement(db: Session, storage: Storage, user: User, document_id: uuid.UUID) -> None:
    document = get_manageable_document(db, user, document_id)
    key = document.storage_path
    db.delete(document)
    db.commit()
    storage.delete(key)
