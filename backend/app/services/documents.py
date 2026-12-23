"""Document upload, listing, download, new versions and delete, with permission rules.

Who can do what:
- See a document: org admins see all; everyone else sees "all_staff" documents
  plus "department" documents of their own department.
- Upload / replace / delete: org admins anywhere; department admins only in their department.
  Employees can't.
"""

import re
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, NotFoundError, PermissionDeniedError, UnsupportedFileTypeError
from app.models import Department, Document, User
from app.models.enums import DocumentStatus, DocumentVisibility, UserRole
from app.services.storage import Storage

# The type is decided by the extension, not by what the browser claims.
ALLOWED_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def safe_filename(name: str | None) -> str:
    """'../My Policy (v2).PDF' -> 'My_Policy_v2.pdf'. Keeps names safe for disk and headers."""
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
    return settings.max_upload_mb * 1024 * 1024


# ---------- permission rules ----------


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
    # "Not found" also for documents the user may not see: don't reveal they exist.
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
    """Check the upload's department against the uploader's role. Returns the department to use."""
    if user.role == UserRole.EMPLOYEE:
        raise PermissionDeniedError("Only admins can upload documents")

    if user.role == UserRole.DEPARTMENT_ADMIN:
        if department_id is None:
            department_id = user.department_id  # default: the admin's own department
        if department_id is None or department_id != user.department_id:
            raise PermissionDeniedError("Department admins can only upload to their department")

    if department_id is not None:
        department = db.get(Department, department_id)
        if department is None or department.organization_id != user.organization_id:
            raise NotFoundError("Department not found")

    if visibility == DocumentVisibility.DEPARTMENT and department_id is None:
        raise AppError("department_id is required when visibility is 'department'")
    return department_id


# ---------- actions ----------


def upload_document(
    db: Session,
    storage: Storage,
    user: User,
    *,
    file: BinaryIO,
    filename: str | None,
    title: str | None,
    visibility: DocumentVisibility,
    department_id: uuid.UUID | None,
) -> Document:
    department_id = _resolve_department(db, user, visibility, department_id)
    name = safe_filename(filename)
    content_type = content_type_for(name)

    document_id = uuid.uuid4()
    key = storage_key(user.organization_id, document_id, 1, name)
    size = storage.save(key, file, max_upload_bytes())  # file first, then the database row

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
        storage.delete(key)  # the row failed: don't leave an orphan file behind
        raise
    db.refresh(document)
    return document


def visible_to(user: User) -> ColumnElement[bool]:
    """can_view() as a SQL condition, so the database filters (lists, search)."""
    in_org = Document.organization_id == user.organization_id
    if user.role == UserRole.ORG_ADMIN:
        return in_org
    return and_(
        in_org,
        or_(
            Document.visibility == DocumentVisibility.ALL_STAFF,
            and_(
                Document.visibility == DocumentVisibility.DEPARTMENT,
                Document.department_id == user.department_id,
            ),
        ),
    )


def list_documents(db: Session, user: User) -> list[Document]:
    stmt = select(Document).where(visible_to(user))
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
    """Upload a new version: the version number goes up and the old file is removed."""
    document = get_manageable_document(db, user, document_id)
    name = safe_filename(filename)
    content_type = content_type_for(name)

    new_version = document.version + 1
    new_key = storage_key(document.organization_id, document.id, new_version, name)
    size = storage.save(new_key, file, max_upload_bytes())
    old_key = document.storage_path

    document.filename = name
    document.content_type = content_type
    document.size_bytes = size
    document.storage_path = new_key
    document.version = new_version
    document.status = DocumentStatus.UPLOADED  # the AI pipeline must process it again
    try:
        db.commit()
    except Exception:
        storage.delete(new_key)
        raise
    storage.delete(old_key)
    db.refresh(document)
    return document


def delete_document(db: Session, storage: Storage, user: User, document_id: uuid.UUID) -> None:
    document = get_manageable_document(db, user, document_id)
    key = document.storage_path
    db.delete(document)
    db.commit()
    storage.delete(key)  # after the commit: a leftover file is better than a row with no file
