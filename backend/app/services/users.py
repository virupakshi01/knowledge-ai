from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.security import hash_password
from app.models import Department, User
from app.models.enums import UserRole
from app.schemas.user import UserCreate


def create_user(db: Session, admin: User, data: UserCreate) -> User:
    email = data.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise ConflictError("Email is already registered!")

    if data.department_id is not None:
        department = db.get(Department, data.department_id)
        if department is None or department.organization_id != admin.organization_id:
            raise NotFoundError("Department Not Found!")

    user = User(
        organization_id=admin.organization_id,
        department_id=data.department_id,
        email=email,
        full_name=data.full_name,
        hashed_password=hash_password(data.password),
        role=data.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)  # reloads the user so created-at available
    return user


def list_users(db: Session, current: User) -> list[User]:
    stmt = (
        select(User)
        .where(User.organization_id == current.organization_id)
        .order_by(User.created_at, User.email)
    )
    if current.role == UserRole.DEPARTMENT_ADMIN:
        stmt = stmt.where(User.department_id == current.department_id)
    return list(db.scalars(stmt))
