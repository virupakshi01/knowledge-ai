"""Shared test setup. pytest loads this file automatically.

Each test gets a fresh, empty in-memory SQLite database, so tests are fast, need no Docker,
and can't affect each other. The app's get_db is swapped for one that uses this database.

Set TEST_DATABASE_URL to run the same tests against real Postgres + pgvector instead (CI does
this, so the Postgres-only code paths such as vector search are tested too). Every table in
that database is emptied after each test, so never point it at a database you care about.
"""

import math
import os
import re
import zlib
from collections.abc import Generator, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event, text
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
from app.ai.embeddings import EmbeddingKind, EmbeddingResult, get_embedder
from app.ai.prompts import PromptTemplate
from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db, get_session_factory
from app.main import app
from app.services.storage import LocalStorage, get_storage


def word_vector(text: str, dimensions: int) -> list[float]:
    """A toy embedding: each word adds 1 to a slot picked by hashing it. Texts that share
    words point in similar directions, which is enough to test search without a real model."""
    vector = [0.0] * dimensions
    for word in re.findall(r"[a-z]+", text.lower()):
        vector[zlib.crc32(word.encode()) % dimensions] += 1.0
    length = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / length for x in vector]


class FakeEmbedder:
    """Stands in for Gemini embeddings in tests. Set `error` to make calls fail."""

    model = "gemini-embedding-001"
    dimensions = settings.embedding_dimensions

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.error: AIError | None = None

    def embed(
        self, texts: list[str], kind: EmbeddingKind, title: str | None = None
    ) -> EmbeddingResult:
        self.calls.append({"texts": texts, "kind": kind, "title": title})
        if self.error:
            raise self.error
        return EmbeddingResult(
            vectors=[word_vector(t, self.dimensions) for t in texts],
            provider="gemini",
            model=self.model,
            input_tokens=sum(max(1, len(t) // 4) for t in texts),
        )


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


TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def postgres_engine() -> Generator[Engine, None, None]:
    """One Postgres connection pool for the whole test run, with fresh tables."""
    assert TEST_DATABASE_URL
    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(request: pytest.FixtureRequest) -> Generator[sessionmaker[Session], None, None]:
    if TEST_DATABASE_URL:
        engine = request.getfixturevalue("postgres_engine")
        yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        # Empty every table, so the next test starts clean (much faster than re-creating them).
        tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
        with engine.begin() as connection:
            connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        return

    # StaticPool + check_same_thread=False: one shared in-memory database for the whole test.
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    # SQLite ignores foreign keys unless asked. Turn them on so ON DELETE CASCADE works
    # like in Postgres (e.g. deleting a document deletes its chunks).
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:  # noqa: ANN001
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def fake_ai() -> FakeAI:
    return FakeAI()


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def client(
    storage_dir: Path,
    session_factory: sessionmaker[Session],
    fake_ai: FakeAI,
    fake_embedder: FakeEmbedder,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    # Run processing jobs inside the test (no Redis, no worker). test_worker.py covers Celery.
    monkeypatch.setattr(settings, "background_jobs", "inline")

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
    app.dependency_overrides[get_embedder] = lambda: fake_embedder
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
