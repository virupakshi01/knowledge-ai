"""The background AI pipeline: upload → summary + tags + usage row."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.client import AIError, get_ai_client
from app.core.config import settings
from app.main import app
from app.models import AIUsage
from tests.conftest import FakeAI, auth, signup


def upload(client: TestClient, token: str, content: bytes = b"Employees get 25 days of leave."):
    response = client.post(
        "/documents",
        files={"file": ("leave-policy.txt", content, "text/plain")},
        data={"title": "Leave policy"},
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def get(client: TestClient, token: str, document_id: str) -> dict:
    return client.get(f"/documents/{document_id}", headers=auth(token)).json()


def test_upload_adds_summary_and_tags(client: TestClient, fake_ai: FakeAI) -> None:
    token = signup(client)

    created = upload(client, token)
    # TestClient runs background tasks before returning, so processing has finished.
    document = get(client, token, created["id"])

    assert created["status"] == "uploaded"  # the upload response doesn't wait for the AI
    assert document["status"] == "ready"
    assert document["summary"] == "Summary of Leave policy."
    assert document["tags"] == ["leave", "hr"]  # lowercased, trimmed, de-duplicated
    assert document["processing_error"] is None
    assert fake_ai.calls[0]["text"] == "Employees get 25 days of leave."


def test_usage_and_cost_are_recorded(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    token = signup(client)
    document = upload(client, token)

    with session_factory() as db:
        usage = db.scalars(select(AIUsage).where(AIUsage.feature == "document_insights")).one()

    assert str(usage.document_id) == document["id"]
    assert usage.feature == "document_insights"
    assert (usage.prompt_name, usage.prompt_version) == ("document_insights", 1)
    assert (usage.input_tokens, usage.output_tokens) == (1000, 100)
    # 1000 input x $4/M + 100 output x $20/M = $0.006
    assert float(usage.cost_usd) == pytest.approx(0.006)
    assert usage.request_id == "req_test"


def test_ai_failure_marks_document_failed_and_retry_works(
    client: TestClient, fake_ai: FakeAI
) -> None:
    token = signup(client)
    fake_ai.error = AIError("The AI service is busy. Try again in a few minutes")

    document = upload(client, token)
    failed = get(client, token, document["id"])

    assert failed["status"] == "failed"
    assert failed["processing_error"] == "The AI service is busy. Try again in a few minutes"
    assert failed["summary"] is None

    fake_ai.error = None
    response = client.post(f"/documents/{document['id']}/process", headers=auth(token))
    retried = get(client, token, document["id"])

    assert response.status_code == 202
    assert retried["status"] == "ready"
    assert retried["processing_error"] is None


def test_too_long_document_fails_without_calling_ai(
    client: TestClient, fake_ai: FakeAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ai_max_document_chars", 10)
    token = signup(client)

    document = upload(client, token, content=b"This text is longer than ten characters.")
    result = get(client, token, document["id"])

    assert result["status"] == "failed"
    assert "too long" in result["processing_error"]
    assert fake_ai.calls == []


def test_empty_file_fails_with_clear_message(client: TestClient, fake_ai: FakeAI) -> None:
    token = signup(client)

    document = upload(client, token, content=b"   \n\n  ")
    result = get(client, token, document["id"])

    assert result["status"] == "failed"
    assert result["processing_error"] == "No readable text found in this file"
    assert fake_ai.calls == []


def test_new_version_is_summarized_again(client: TestClient, fake_ai: FakeAI) -> None:
    token = signup(client)
    document = upload(client, token)
    fake_ai.output = {"summary": "Leave is now 30 days.", "tags": ["leave"]}

    client.put(
        f"/documents/{document['id']}/file",
        files={"file": ("leave-policy.txt", b"Employees get 30 days of leave.", "text/plain")},
        headers=auth(token),
    )
    result = get(client, token, document["id"])

    assert result["version"] == 2
    assert result["summary"] == "Leave is now 30 days."
    assert fake_ai.calls[-1]["text"] == "Employees get 30 days of leave."


def test_ai_turned_off_skips_processing(client: TestClient, fake_ai: FakeAI) -> None:
    app.dependency_overrides[get_ai_client] = lambda: None
    token = signup(client)

    document = upload(client, token)

    assert get(client, token, document["id"])["status"] == "uploaded"
    assert fake_ai.calls == []
    response = client.post(f"/documents/{document['id']}/process", headers=auth(token))
    assert response.status_code == 400


def test_employee_cannot_reprocess(client: TestClient) -> None:
    admin = signup(client)
    document = upload(client, admin)
    client.post(
        "/users",
        json={"email": "emma@acme.example.com", "full_name": "Emma", "password": "emma-pass-1"},
        headers=auth(admin),
    )
    employee = client.post(
        "/auth/login", data={"username": "emma@acme.example.com", "password": "emma-pass-1"}
    ).json()["access_token"]

    response = client.post(f"/documents/{document['id']}/process", headers=auth(employee))

    assert response.status_code == 403
