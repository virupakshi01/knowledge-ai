"""Shared test setup. pytest loads this file automatically.

Each test gets a fresh, empty in-memory SQLite database, so tests are fast, need no Docker,
and can't affect each other. The app's get_db is swapped for one that uses this database.
"""

from collections.abc import Generator, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.ai.client import (
    AIError,
    AIResult,
    ChatDone,
    ChatMessage,
    get_ai_client,
    get_chat_ai_client,
)
from app.ai.prompts import PromptTemplate
from app.db.base import Base
from app.db.session import get_db, get_session_factory
from app.main import app
from app.services.storage import LocalStorage, get_storage


class FakeAI:
    """Stands in for Claude in tests: no network, no cost, predictable answers.

    Set `error` to make the next calls fail, or `output` to change the answer.
    `calls` records what was sent, so tests can check the prompt.
    """

    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []
        self.error: AIError | None = None
        self.output: dict | None = None
        # chat
        self.chat_calls: list[dict] = []
        self.chat_reply = "Employees get 25 days of leave."
        self.chat_error: AIError | None = None

    def generate_structured(
        self, prompt: PromptTemplate, output_type: type, **values: str
    ) -> AIResult:
        self.calls.append({"prompt": prompt.name, **values})
        if self.error:
            raise self.error
        output = self.output or {
            "summary": f"Summary of {values['title']}.",
            "tags": ["Leave", "leave", " HR "],
        }
        return AIResult(
            output=output_type(**output),
            provider="anthropic",
            model="claude-opus-5-5",
            input_tokens=1000,
            output_tokens=100,
            cache_read_tokens=0,
            cache_write_tokens=0,
            request_id="req_test",
        )

    def stream_chat(self, system: str, messages: list[ChatMessage]) -> Iterator[str | ChatDone]:
        """Streams `chat_reply` word by word. `chat_error` fails after the first word."""
        self.chat_calls.append({"system": system, "messages": messages})
        words = self.chat_reply.split(" ")
        for index, word in enumerate(words):
            yield word if index == len(words) - 1 else word + " "
            if self.chat_error:
                raise self.chat_error
        yield ChatDone(
            provider="anthropic",
            model="claude-opus-5-5",
            input_tokens=2000,
            output_tokens=50,
            cache_read_tokens=1500,
            cache_write_tokens=0,
            request_id="req_chat",
        )


@pytest.fixture
def storage_dir(tmp_path: Path) -> Path:
    """A temporary folder for uploaded files; pytest deletes it after the test."""
    return tmp_path / "storage"


@pytest.fixture
def session_factory() -> Generator[sessionmaker[Session], None, None]:
    # StaticPool + check_same_thread=False: one shared in-memory database for the whole test.
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def fake_ai() -> FakeAI:
    return FakeAI()


@pytest.fixture
def client(
    storage_dir: Path, session_factory: sessionmaker[Session], fake_ai: FakeAI
) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    app.dependency_overrides[get_storage] = lambda: LocalStorage(storage_dir)
    app.dependency_overrides[get_ai_client] = lambda: fake_ai
    app.dependency_overrides[get_chat_ai_client] = lambda: fake_ai
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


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
