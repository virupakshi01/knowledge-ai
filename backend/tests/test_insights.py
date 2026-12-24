"""Admin Insights: question counts, answer quality, feedback, cost, document health."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from tests.conftest import add_user, auth, signup
from tests.test_ask import LEAVE, ask, start_ask, upload


@pytest.fixture(autouse=True)
def lenient_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "search_min_similarity", 0.2)


def test_insights_summarize_usage(client: TestClient) -> None:
    admin = signup(client)
    upload(client, admin, "Leave policy", LEAVE)
    employee = add_user(client, admin, "sam@acme.example.com", "employee")
    conversation = start_ask(client, employee)

    answered = ask(client, employee, conversation["id"], "How many days of annual leave?")
    # New conversations, so the search doesn't add the leave question as context.
    ask(client, employee, start_ask(client, employee)["id"], "Parking garage location?")
    ask(client, employee, start_ask(client, employee)["id"], "parking garage location")
    answer_id = answered[-1][1]["message_id"]
    client.put(
        f"/conversations/{conversation['id']}/messages/{answer_id}/feedback",
        json={"rating": "down"},
        headers=auth(employee),
    )

    response = client.get("/insights", headers=auth(admin))
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["questions"] == 3
    assert data["answered_rate"] == pytest.approx(1 / 3)
    assert data["helpful_rate"] == 0
    assert data["feedback_down"] == 1
    # The same question asked twice (different case, no "?") is grouped.
    assert data["unanswered"][0]["count"] == 2
    assert data["unanswered"][0]["question"].lower().startswith("parking garage")
    assert data["disliked"][0]["question"] == "How many days of annual leave?"
    features = {c["feature"] for c in data["cost_by_feature"]}
    assert {"document_insights", "document_indexing", "ask", "ask_search"} <= features
    assert float(data["ai_cost_usd"]) > 0
    assert data["documents"] == {
        "total": 1,
        "searchable": 1,
        "processing": 0,
        "failed": 0,
        "not_indexed": 0,
    }


def test_insights_are_for_org_admins_of_their_own_org_only(client: TestClient) -> None:
    admin = signup(client)
    employee = add_user(client, admin, "sam@acme.example.com", "employee")
    assert client.get("/insights", headers=auth(employee)).status_code == 403

    upload(client, admin, "Leave policy", LEAVE)
    ask(client, admin, start_ask(client, admin)["id"], "How many days of annual leave?")
    other = signup(client, email="bob@globex.example.com", slug="globex")
    data = client.get("/insights", headers=auth(other)).json()
    assert data["questions"] == 0
    assert data["documents"]["total"] == 0
    assert data["answered_rate"] is None


def test_days_must_be_sensible(client: TestClient) -> None:
    admin = signup(client)
    assert client.get("/insights?days=0", headers=auth(admin)).status_code == 422
