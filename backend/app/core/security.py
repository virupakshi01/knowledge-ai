from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Hash a password using Argon2."""
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    return password_hash.verify(password, hashed_password)


def create_access_token(subject: str, extra_claims: dict[str, str] | None = None) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,  # subject is typically the user ID or username
        "iat": now,
        "exp": now
        + timedelta(minutes=get_settings().jwt_access_token_expire_minutes),  # expiration time
        **(extra_claims or {}),
    }
    return jwt.encode(
        payload, get_settings().jwt_secret_key, algorithm=get_settings().jwt_algorithm
    )


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token, get_settings().jwt_secret_key, algorithms=[get_settings().jwt_algorithm]
    )
