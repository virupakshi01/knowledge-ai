import uuid
from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User
from app.models.enums import UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

DbSession = Annotated[Session, Depends(get_db)]
TokenStr = Annotated[str, Depends(oauth2_scheme)]


def get_current_user(db: DbSession, token: TokenStr) -> User:
    credential_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise credential_error from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise credential_error
    return user


CurrentUser = Annotated[(User, Depends(get_current_user))]


def require_roles(*roles: UserRole) -> Callable[[User], User]:
    def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="You don't have permission to do this"
            )
        return user

    return checker


OrgAdmin = Annotated[(User, Depends(require_roles(UserRole.ORG_ADMIN)))]
AnyAdmin = Annotated[(User, Depends(require_roles(UserRole.ORG_ADMIN, UserRole.DEPARTMENT_ADMIN)))]
