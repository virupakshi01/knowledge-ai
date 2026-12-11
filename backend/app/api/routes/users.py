from fastapi import APIRouter, status

from app.api.deps import AnyAdmin, DbSession, OrgAdmin
from app.models import User
from app.schemas.user import UserCreate, UserRead
from app.services import users as users_service

router = APIRouter(prefix="/users", tags=["users"])


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(data: UserCreate, admin: OrgAdmin, db: DbSession) -> User:
    return users_service.create_user(db, admin, data)


@router.get("", response_model=list[UserRead])
def list_users(admin: AnyAdmin, db: DbSession) -> list[User]:
    return users_service.list_users(db, admin)
