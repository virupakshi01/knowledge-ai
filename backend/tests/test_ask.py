"""Ask the company: permission-aware search, citations, not-found, follow-ups, feedback."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.client import AIError
from app.ai.prompts import NOT_FOUND_ANSWER
from app.core.config import settings
from app.models import AIUsage, Document
from tests.conftest import FakeAI, FakeEmbedder, add_department, add_user, auth, signup
from tests.test_chat import parse_sse

LEAVE = b"Employees get 25 days of paid annual leave each year."
SALARY = b"Engineering salary bands: junior engineers earn between 40k and 55k."


def upload(client: TestClient, token: str, title: str, content: bytes, **form: str) -> dict:
    response = client.post(
        "/documents",
        files={"file": (f"{title}.txt", content, "text/plain")},
        data={"title": title, **form},
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def start_ask(client: TestClient, token: str) -> dict:
    response = client.post("/conversations", json={}, headers=auth(token))
    assert response.status_code == 201, response.text
    return response.json()


def ask(client: TestClient, token: str, conversation_id: str, question: str) -> list:
    response = client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": question},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return parse_sse(response.text)


@pytest.fixture(autouse=True)
def lenient_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    # The fake word-count embeddings score lower than real ones; questions that share
    # a couple of words with a document should still count as a match.
    monkeypatch.setattr(settings, "search_min_similarity", 0.2)


def test_answer_cites_sources_and_suggests_follow_ups(client: TestClient, fake_ai: FakeAI) -> None:
    token = signup(client)
    upload(client, token, "Leave policy", LEAVE)
    conversation = start_ask(client, token)
    assert conversation["document_id"] is None
    fake_ai.chat_reply = (
        "Employees get 25 days [1].\n<follow_ups>\n- Can leave carry over?\n</follow_ups>"
    )

    events = ask(
        client, token, conversation["id"], "How many days of annual leave do employees get?"
    )

    names = [name for name, _ in events]
    assert names[:2] == ["start", "sources"]
    assert names[-1] == "done"
    shown = "".join(data["text"] for name, data in events if name == "delta")
    assert shown.strip() == "Employees get 25 days [1]."  # the follow-ups block is hidden
    done = events[-1][1]
    assert done["follow_ups"] == ["Can leave carry over?"]
    assert done["sources"][0]["document_title"] == "Leave policy"
    assert done["sources"][0]["cited"] is True

    # The model saw the numbered source and the question.
    sent = fake_ai.chat_calls[-1]["messages"][-1].content
    assert '<source number="1">' in sent and "25 days of paid annual leave" in sent

    detail = client.get(f"/conversations/{conversation['id']}", headers=auth(token)).json()
    assert detail["title"] == "How many days of annual leave do employees get?"
    answer = detail["messages"][-1]
    assert answer["sources"][0]["cited"] is True
    assert answer["follow_ups"] == ["Can leave carry over?"]


def test_nothing_relevant_says_not_found_without_calling_the_model(
    client: TestClient, fake_ai: FakeAI
) -> None:
    token = signup(client)
    upload(client, token, "Leave policy", LEAVE)
    conversation = start_ask(client, token)
    fake_ai.chat_calls.clear()

    events = ask(client, token, conversation["id"], "Where is the parking garage?")

    assert fake_ai.chat_calls == []
    assert events[1] == ("sources", {"sources": []})
    assert "".join(d["text"] for n, d in events if n == "delta") == NOT_FOUND_ANSWER


def test_department_documents_never_reach_other_departments(
    client: TestClient,
    session_factory: sessionmaker[Session],
    fake_ai: FakeAI,
) -> None:
    admin = signup(client)
    engineering = add_department(client, admin, "Engineering")
    sales = add_department(client, admin, "Sales")
    upload(
        client, admin, "Salary bands", SALARY, visibility="department", department_id=engineering
    )
    seller = add_user(client, admin, "sam@acme.example.com", "employee", sales)
    engineer = add_user(client, admin, "eve@acme.example.com", "employee", engineering)
    question = "What do junior engineers earn in salary?"

    events = ask(client, seller, start_ask(client, seller)["id"], question)
    assert events[1] == ("sources", {"sources": []})  # filtered before ranking

    events = ask(client, engineer, start_ask(client, engineer)["id"], question)
    assert events[1][1]["sources"][0]["document_title"] == "Salary bands"


def test_follow_up_search_includes_previous_question(
    client: TestClient, fake_embedder: FakeEmbedder
) -> None:
    token = signup(client)
    upload(client, token, "Leave policy", LEAVE)
    conversation = start_ask(client, token)
    ask(client, token, conversation["id"], "How much annual leave do employees get?")
    ask(client, token, conversation["id"], "And part-timers?")

    query = fake_embedder.calls[-1]
    assert query["kind"] == "query"
    assert query["texts"] == ["How much annual leave do employees get?\nAnd part-timers?"]


def test_costs_are_recorded(client: TestClient, session_factory: sessionmaker[Session]) -> None:
    token = signup(client)
    upload(client, token, "Leave policy", LEAVE)
    ask(client, token, start_ask(client, token)["id"], "How many days of annual leave?")

    with session_factory() as db:
        features = set(db.scalars(select(AIUsage.feature)))
    assert {"ask_search", "ask"} <= features


def test_search_failure_removes_the_question(
    client: TestClient, fake_embedder: FakeEmbedder
) -> None:
    token = signup(client)
    upload(client, token, "Leave policy", LEAVE)
    conversation = start_ask(client, token)
    fake_embedder.error = AIError("The AI service is busy")

    events = ask(client, token, conversation["id"], "How many days of leave?")

    assert events[-1] == ("error", {"message": "Search failed: The AI service is busy"})
    detail = client.get(f"/conversations/{conversation['id']}", headers=auth(token)).json()
    assert detail["messages"] == []


def test_feedback_on_answers(client: TestClient) -> None:
    token = signup(client)
    upload(client, token, "Leave policy", LEAVE)
    conversation = start_ask(client, token)
    events = ask(client, token, conversation["id"], "How many days of annual leave?")
    question_id, answer_id = events[0][1]["message_id"], events[-1][1]["message_id"]
    url = f"/conversations/{conversation['id']}/messages/{{}}/feedback"

    response = client.put(url.format(answer_id), json={"rating": "down"}, headers=auth(token))
    assert response.status_code == 200
    assert response.json()["feedback"] == "down"

    cleared = client.put(url.format(answer_id), json={"rating": None}, headers=auth(token))
    assert cleared.json()["feedback"] is None

    on_question = client.put(url.format(question_id), json={"rating": "up"}, headers=auth(token))
    assert on_question.status_code == 400

    other = signup(client, email="bob@globex.example.com", slug="globex")
    hidden = client.put(url.format(answer_id), json={"rating": "up"}, headers=auth(other))
    assert hidden.status_code == 404


def test_sources_carry_a_short_quote(client: TestClient) -> None:
    token = signup(client)
    upload(client, token, "Leave policy", LEAVE)
    events = ask(client, token, start_ask(client, token)["id"], "How many days of annual leave?")

    source = events[-1][1]["sources"][0]
    assert source["snippet"] == LEAVE.decode()


def test_quotes_disappear_when_the_document_is_no_longer_visible(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    admin = signup(client)
    engineering = add_department(client, admin, "Engineering")
    employee = add_user(client, admin, "sam@acme.example.com", "employee")
    document = upload(client, admin, "Leave policy", LEAVE)
    conversation = start_ask(client, employee)
    ask(client, employee, conversation["id"], "How many days of annual leave?")

    # The document moves to a department the employee isn't in.
    with session_factory() as db:
        row = db.get(Document, uuid.UUID(document["id"]))
        row.visibility, row.department_id = "department", uuid.UUID(engineering)
        db.commit()

    detail = client.get(f"/conversations/{conversation['id']}", headers=auth(employee)).json()
    assert detail["messages"][-1]["sources"] == []
