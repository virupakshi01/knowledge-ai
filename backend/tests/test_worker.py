"""The Celery worker: uploads go to the queue, the task processes them, Redis-down fallback."""

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app import worker
from app.api.routes import documents as documents_routes
from app.core.config import settings
from app.models import Document, DocumentChunk
from app.services.storage import LocalStorage
from tests.conftest import FakeAI, FakeEmbedder, auth, signup


def upload(client: TestClient, token: str) -> dict:
    response = client.post(
        "/documents",
        files={"file": ("leave.txt", b"Employees get 25 days of paid leave.", "text/plain")},
        data={"title": "Leave policy"},
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """Celery mode, with the queue replaced by a list (no Redis needed)."""
    jobs: list[uuid.UUID] = []
    monkeypatch.setattr(settings, "background_jobs", "celery")
    monkeypatch.setattr(documents_routes, "enqueue_processing", jobs.append)
    return jobs


def test_upload_puts_a_job_on_the_queue(
    client: TestClient, queued: list[uuid.UUID], fake_ai: FakeAI
) -> None:
    token = signup(client)
    document = upload(client, token)

    assert queued == [uuid.UUID(document["id"])]
    assert fake_ai.calls == []  # nothing ran in the API process
    detail = client.get(f"/documents/{document['id']}", headers=auth(token)).json()
    assert detail["status"] == "uploaded"  # waiting for the worker


def test_reindex_queues_one_job_per_document(client: TestClient, queued: list) -> None:
    token = signup(client)
    upload(client, token)
    upload(client, token)
    queued.clear()

    response = client.post("/documents/reindex", headers=auth(token))

    assert response.json() == {"scheduled": 2}
    assert len(queued) == 2


def test_queue_down_falls_back_to_processing_in_the_api(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def redis_down(document_id: uuid.UUID) -> None:
        raise worker.QueueUnavailable("Error 10061 connecting to localhost:6379")

    monkeypatch.setattr(settings, "background_jobs", "celery")
    monkeypatch.setattr(documents_routes, "enqueue_processing", redis_down)
    token = signup(client)

    document = upload(client, token)

    detail = client.get(f"/documents/{document['id']}", headers=auth(token)).json()
    assert detail["status"] == "ready"  # processed anyway; the upload didn't fail


def test_task_processes_the_document(
    client: TestClient,
    queued: list[uuid.UUID],
    session_factory: sessionmaker[Session],
    storage_dir: Path,
    fake_ai: FakeAI,
    fake_embedder: FakeEmbedder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The worker builds its own database session, storage and AI clients from settings;
    # point those at the test ones.
    monkeypatch.setattr(worker, "get_session_factory", lambda: session_factory)
    monkeypatch.setattr(worker, "get_storage", lambda: LocalStorage(storage_dir))
    monkeypatch.setattr(worker, "get_ai_client", lambda: fake_ai)
    monkeypatch.setattr(worker, "get_embedder", lambda: fake_embedder)
    token = signup(client)
    document = upload(client, token)

    # .apply() runs the task right here, exactly as the worker would, without Redis.
    worker.process_document_task.apply(args=[str(queued[0])]).get()

    with session_factory() as db:
        row = db.get(Document, uuid.UUID(document["id"]))
        assert row.status == "ready"
        assert row.summary == "Summary of Leave policy."
        assert db.query(DocumentChunk).filter_by(document_id=row.id).count() == 1


def test_task_skips_when_ai_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    called = []
    monkeypatch.setattr(worker, "get_ai_client", lambda: None)
    monkeypatch.setattr(worker, "process_document", lambda *a, **k: called.append(a))

    worker.process_document_task.apply(args=[str(uuid.uuid4())]).get()

    assert called == []


def test_enqueue_reports_redis_down(monkeypatch: pytest.MonkeyPatch) -> None:
    # A port nothing listens on: the real Celery client must fail fast with QueueUnavailable.
    monkeypatch.setattr(worker.celery_app.conf, "broker_url", "redis://127.0.0.1:1/0")
    monkeypatch.setattr(worker.celery_app, "_pool", None)  # new connections use that URL

    with pytest.raises(worker.QueueUnavailable):
        worker.enqueue_processing(uuid.uuid4())
