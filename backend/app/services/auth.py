from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Organization, User
from app.models.enums import UserRole
from app.schemas.auth import SignupRequest


def signup(db: Session, data: SignupRequest) -> User:
    email = data.email.lower()
    if db.scalar(select(Organization).where(Organization.slug == data.organization_slug)):
        raise ConflictError("Organization slug is ready taken!")
    if db.scalar(select(User).where(User.email == email)):
        raise ConflictError("Email is already registered!")

    organization = Organization(name=data.organization_name, slug=data.organization_slug)
    user = User(
        organization=organization,
        email=email,
        full_name=data.full_name,
        hashed_password=hash_password(data.password),
        role=UserRole.ORG_ADMIN,
    )
    db.add_all([organization, user])
    db.commit()
    db.refresh(user)  # reloads the user so created-at available
    return user


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        hash_password(password)
        return None
    if not verify_password(password, user.hashed_password) or not user.is_active:
        return None
    return user


def issue_token(user: User) -> str:
    return create_access_token(
        str(user.id),
        {"org": str(user.organization_id), "role": user.role.value},
    )
