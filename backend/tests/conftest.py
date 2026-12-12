"""Shared test setup. pytest loads this file automatically.
Each test gets a fresh, empty in-memory SQLite database, so tests are fast, need no Docker,
and can't affect each other. The app's get_db is swapped for one that uses this database.
"""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services.storage import LocalStorage, get_storage


@pytest.fixture
def storage_dir(tmp_path: Path) -> Path:
    """A temporary folder for uploaded files; pytest deletes it after the test."""
    return tmp_path / "storage"


@pytest.fixture
def client(storage_dir: Path) -> Generator[TestClient, None, None]:
    # StaticPool + check_same_thread=False: one shared in-memory database for the whole test.
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Generator[Session, None, None]:
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage] = lambda: LocalStorage(storage_dir)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def signup(
    client: TestClient,
    email: str = "admin@acme.example.com",
    slug: str = "acme",
    password: str = "s3cret-pass",
) -> str:
    """Create an organization + org admin and return their token."""
    response = client.post(
        "/auth/signup",
        json={
            "organization_name": slug.title(),
            "organization_slug": slug,
            "full_name": "Ada Admin",
            "email": email,
            "password": password,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["access_token"]


def login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def add_department(client: TestClient, admin_token: str, name: str) -> str:
    response = client.post("/departments", json={"name": name}, headers=auth(admin_token))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def add_user(
    client: TestClient,
    admin_token: str,
    email: str,
    role: str = "employee",
    department_id: str | None = None,
    password: str = "user-pass-123",
) -> str:
    """Create a user and return their login token."""
    response = client.post(
        "/users",
        json={
            "email": email,
            "full_name": email.split("@")[0].title(),
            "password": password,
            "role": role,
            "department_id": department_id,
        },
        headers=auth(admin_token),
    )
    assert response.status_code == 201, response.text
    return login(client, email, password)
