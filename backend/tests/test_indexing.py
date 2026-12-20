"""Search indexing: chunks + embeddings saved during processing, replaced and removed."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.client import AIError
from app.ai.embeddings import get_embedder
from app.core.config import settings
from app.main import app
from app.models import AIUsage, DocumentChunk
from tests.conftest import FakeEmbedder, add_user, auth, signup

POLICY = (
    b"# Leave policy\n\n## Annual leave\n\nEmployees get 25 days of paid leave.\n\n"
    b"## Carry-over\n\nUp to 5 unused days carry over to next year."
)


def upload(client: TestClient, token: str, content: bytes = POLICY) -> dict:
    response = client.post(
        "/documents",
        files={"file": ("leave.md", content, "text/markdown")},
        data={"title": "Leave policy"},
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def chunks_for(session_factory: sessionmaker[Session], document_id: str) -> list[DocumentChunk]:
    with session_factory() as db:
        stmt = (
            select(DocumentChunk)
            .where(DocumentChunk.document_id == uuid.UUID(document_id))
            .order_by(DocumentChunk.chunk_index)
        )
        return list(db.scalars(stmt))


@pytest.fixture
def small_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tiny chunks so the short test document splits into several."""
    monkeypatch.setattr(settings, "chunk_size_tokens", 12)
    monkeypatch.setattr(settings, "chunk_overlap_tokens", 0)


def test_upload_creates_chunks_with_embeddings(
    client: TestClient,
    session_factory: sessionmaker[Session],
    fake_embedder: FakeEmbedder,
    small_chunks: None,
) -> None:
    token = signup(client)

    document = upload(client, token)
    chunks = chunks_for(session_factory, document["id"])
    detail = client.get(f"/documents/{document['id']}", headers=auth(token)).json()

    assert len(chunks) >= 2
    assert detail["status"] == "ready"
    assert detail["chunk_count"] == len(chunks)
    assert all(len(c.embedding) == settings.embedding_dimensions for c in chunks)
    assert all(c.embedding_model == "gemini-embedding-001" for c in chunks)
    carry_over = next(c for c in chunks if "carry over" in c.content)
    assert carry_over.section == "Leave policy › Carry-over"
    call = fake_embedder.calls[0]
    assert (call["kind"], call["title"]) == ("document", "Leave policy")


def test_indexing_cost_is_recorded(client: TestClient, session_factory) -> None:
    token = signup(client)
    upload(client, token)

    with session_factory() as db:
        usage = db.scalars(select(AIUsage).where(AIUsage.feature == "document_indexing")).one()

    assert (usage.provider, usage.model) == ("gemini", "gemini-embedding-001")
    assert usage.input_tokens > 0 and usage.output_tokens == 0
    assert usage.cost_usd is not None


def test_new_version_replaces_chunks(client: TestClient, session_factory) -> None:
    token = signup(client)
    document = upload(client, token)

    client.put(
        f"/documents/{document['id']}/file",
        files={"file": ("leave.md", b"Employees now get 30 days of leave.", "text/markdown")},
        headers=auth(token),
    )
    chunks = chunks_for(session_factory, document["id"])

    assert [c.content for c in chunks] == ["Employees now get 30 days of leave."]
    assert not any("25 days" in c.content for c in chunks)  # old version is gone


def test_delete_removes_chunks(client: TestClient, session_factory) -> None:
    token = signup(client)
    document = upload(client, token)
    assert chunks_for(session_factory, document["id"])

    client.delete(f"/documents/{document['id']}", headers=auth(token))

    assert chunks_for(session_factory, document["id"]) == []


def test_embedding_failure_marks_document_failed(
    client: TestClient, session_factory, fake_embedder: FakeEmbedder
) -> None:
    fake_embedder.error = AIError("The AI service is busy. Try again in a few minutes")
    token = signup(client)

    document = upload(client, token)
    detail = client.get(f"/documents/{document['id']}", headers=auth(token)).json()
    with session_factory() as db:
        features = set(db.scalars(select(AIUsage.feature)))

    assert detail["status"] == "failed"
    assert detail["processing_error"].startswith("Indexing for search failed:")
    assert detail["chunk_count"] == 0
    assert features == {"document_insights"}  # the summary call still got logged


def test_failed_reindex_keeps_old_chunks(
    client: TestClient, session_factory, fake_embedder: FakeEmbedder
) -> None:
    token = signup(client)
    document = upload(client, token)
    before = [c.content for c in chunks_for(session_factory, document["id"])]

    fake_embedder.error = AIError("boom")
    client.post(f"/documents/{document['id']}/process", headers=auth(token))

    assert [c.content for c in chunks_for(session_factory, document["id"])] == before


def test_no_embedder_means_no_chunks(client: TestClient, session_factory) -> None:
    app.dependency_overrides[get_embedder] = lambda: None
    token = signup(client)

    document = upload(client, token)
    detail = client.get(f"/documents/{document['id']}", headers=auth(token)).json()

    assert detail["status"] == "ready"
    assert detail["chunk_count"] == 0


def test_reindex_all(client: TestClient, fake_embedder: FakeEmbedder) -> None:
    token = signup(client)
    upload(client, token)
    upload(client, token, b"Second document about expenses.")
    calls_before = len(fake_embedder.calls)

    response = client.post("/documents/reindex", headers=auth(token))

    assert response.status_code == 202
    assert response.json() == {"scheduled": 2}
    assert len(fake_embedder.calls) == calls_before + 2


def test_employee_cannot_reindex_all(client: TestClient) -> None:
    admin = signup(client)
    employee = add_user(client, admin, "emma@acme.example.com")

    assert client.post("/documents/reindex", headers=auth(employee)).status_code == 403
