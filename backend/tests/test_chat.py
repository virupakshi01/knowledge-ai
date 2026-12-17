"""Chat with a document: conversations, streaming answers (SSE), history, permissions."""

import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.client import AIError, get_ai_client
from app.core.config import settings
from app.main import app
from app.models import AIUsage, Document
from tests.conftest import FakeAI, add_department, add_user, auth, signup


def parse_sse(body: str) -> list[tuple[str, dict]]:
    """Turn an SSE response body into [(event, data), ...]."""
    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def upload(client: TestClient, token: str, **form: str) -> dict:
    response = client.post(
        "/documents",
        files={"file": ("leave-policy.txt", b"Employees get 25 days of leave.", "text/plain")},
        data={"title": "Leave policy", **form},
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def start_chat(client: TestClient, token: str, document_id: str) -> dict:
    response = client.post("/conversations", json={"document_id": document_id}, headers=auth(token))
    assert response.status_code == 201, response.text
    return response.json()


def ask(client: TestClient, token: str, conversation_id: str, question: str):
    return client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": question},
        headers=auth(token),
    )


@pytest.fixture
def chat(client: TestClient) -> dict:
    token = signup(client)
    document = upload(client, token)  # processed by FakeAI → ready
    conversation = start_chat(client, token, document["id"])
    return {"token": token, "document": document, "conversation": conversation}


def test_start_and_list_conversations(client: TestClient, chat: dict) -> None:
    conversation = chat["conversation"]

    listed = client.get("/conversations", headers=auth(chat["token"])).json()

    assert conversation["title"] == "Leave policy"
    assert conversation["document_title"] == "Leave policy"
    assert [c["id"] for c in listed] == [conversation["id"]]


def test_answer_streams_as_server_sent_events(
    client: TestClient, chat: dict, fake_ai: FakeAI
) -> None:
    response = ask(client, chat["token"], chat["conversation"]["id"], "How much leave?")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names[0] == "start" and names[-1] == "done"
    assert set(names[1:-1]) == {"delta"}
    answer = "".join(data["text"] for name, data in events if name == "delta")
    assert answer == "Employees get 25 days of leave."
    assert events[-1][1]["truncated"] is False


def test_document_text_goes_in_system_prompt(
    client: TestClient, chat: dict, fake_ai: FakeAI
) -> None:
    ask(client, chat["token"], chat["conversation"]["id"], "How much leave?")

    call = fake_ai.chat_calls[0]
    assert "Employees get 25 days of leave." in call["system"]
    assert "Title: Leave policy" in call["system"]
    assert [(m.role, m.content) for m in call["messages"]] == [("user", "How much leave?")]


def test_messages_are_saved_and_usage_recorded(
    client: TestClient, chat: dict, session_factory: sessionmaker[Session]
) -> None:
    conversation_id = chat["conversation"]["id"]
    ask(client, chat["token"], conversation_id, "How much leave?")

    detail = client.get(f"/conversations/{conversation_id}", headers=auth(chat["token"])).json()
    with session_factory() as db:
        usage = db.scalars(select(AIUsage).where(AIUsage.feature == "chat")).one()

    assert [(m["role"], m["content"]) for m in detail["messages"]] == [
        ("user", "How much leave?"),
        ("assistant", "Employees get 25 days of leave."),
    ]
    assert (usage.prompt_name, usage.cache_read_tokens) == ("chat_with_document", 1500)
    assert str(usage.document_id) == chat["document"]["id"]


def test_follow_up_questions_include_history(
    client: TestClient, chat: dict, fake_ai: FakeAI
) -> None:
    conversation_id = chat["conversation"]["id"]
    ask(client, chat["token"], conversation_id, "How much leave?")
    fake_ai.chat_reply = "Yes, unused days carry over."

    ask(client, chat["token"], conversation_id, "Do unused days carry over?")

    sent = [(m.role, m.content) for m in fake_ai.chat_calls[1]["messages"]]
    assert sent == [
        ("user", "How much leave?"),
        ("assistant", "Employees get 25 days of leave."),
        ("user", "Do unused days carry over?"),
    ]


def test_history_is_limited(
    client: TestClient, chat: dict, fake_ai: FakeAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "chat_history_messages", 2)
    conversation_id = chat["conversation"]["id"]
    for question in ("First?", "Second?", "Third?"):
        ask(client, chat["token"], conversation_id, question)

    sent = [m.content for m in fake_ai.chat_calls[2]["messages"]]
    assert sent == ["Second?", "Employees get 25 days of leave.", "Third?"]


def test_ai_error_mid_stream_sends_error_event_and_drops_question(
    client: TestClient, chat: dict, fake_ai: FakeAI
) -> None:
    fake_ai.chat_error = AIError("The AI service is busy. Try again in a few minutes")
    conversation_id = chat["conversation"]["id"]

    events = parse_sse(ask(client, chat["token"], conversation_id, "How much leave?").text)
    detail = client.get(f"/conversations/{conversation_id}", headers=auth(chat["token"])).json()

    assert [name for name, _ in events] == ["start", "delta", "error"]
    assert events[-1][1]["message"] == "The AI service is busy. Try again in a few minutes"
    assert detail["messages"] == []  # the unanswered question was removed


def test_extracted_text_is_saved_during_processing(
    chat: dict, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as db:
        document = db.get(Document, uuid.UUID(chat["document"]["id"]))
        assert document.extracted_text == "Employees get 25 days of leave."


def test_cannot_chat_before_document_is_ready(client: TestClient) -> None:
    app.dependency_overrides[get_ai_client] = lambda: None  # no summary → stays "uploaded"
    token = signup(client)
    document = upload(client, token)

    response = client.post(
        "/conversations", json={"document_id": document["id"]}, headers=auth(token)
    )

    assert response.status_code == 400


def test_cannot_chat_about_document_you_cannot_see(client: TestClient) -> None:
    admin = signup(client)
    hr = add_department(client, admin, "HR")
    it = add_department(client, admin, "IT")
    it_employee = add_user(client, admin, "ivan@acme.example.com", department_id=it)
    document = upload(client, admin, visibility="department", department_id=hr)

    response = client.post(
        "/conversations", json={"document_id": document["id"]}, headers=auth(it_employee)
    )

    assert response.status_code == 404


def test_conversations_are_private(client: TestClient, chat: dict) -> None:
    colleague = add_user(client, chat["token"], "emma@acme.example.com")
    conversation_id = chat["conversation"]["id"]

    assert (
        client.get(f"/conversations/{conversation_id}", headers=auth(colleague)).status_code == 404
    )
    assert ask(client, colleague, conversation_id, "Hi?").status_code == 404
    assert client.get("/conversations", headers=auth(colleague)).json() == []


def test_delete_conversation(client: TestClient, chat: dict) -> None:
    conversation_id = chat["conversation"]["id"]

    response = client.delete(f"/conversations/{conversation_id}", headers=auth(chat["token"]))

    assert response.status_code == 204
    assert (
        client.get(f"/conversations/{conversation_id}", headers=auth(chat["token"])).status_code
        == 404
    )


def test_stopping_mid_answer_saves_partial_answer(
    client: TestClient,
    chat: dict,
    fake_ai: FakeAI,
    session_factory: sessionmaker[Session],
    storage_dir,
) -> None:
    """What happens when the browser disconnects: the generator is closed mid-stream."""
    from app.services.chat import STOPPED_NOTE, stream_reply
    from app.services.storage import LocalStorage

    conversation_id = uuid.UUID(chat["conversation"]["id"])
    events = stream_reply(
        conversation_id,
        "How much leave?",
        session_factory=session_factory,
        storage=LocalStorage(storage_dir),
        ai=fake_ai,
    )
    next(events)  # start
    next(events)  # first word: "Employees "
    events.close()  # the browser went away

    detail = client.get(f"/conversations/{conversation_id}", headers=auth(chat["token"])).json()
    assert [(m["role"], m["content"]) for m in detail["messages"]] == [
        ("user", "How much leave?"),
        ("assistant", "Employees " + STOPPED_NOTE),
    ]


def test_close_on_disconnect_closes_the_generator() -> None:
    import anyio

    from app.services.chat import close_on_disconnect

    closed = []

    def events():
        try:
            yield "one"
            yield "two"
        except GeneratorExit:
            closed.append(True)
            raise

    async def read_one_then_leave() -> list[str]:
        stream = close_on_disconnect(events())
        first = await anext(stream)
        await stream.aclose()  # what Starlette's cancellation leads to
        return [first]

    assert anyio.run(read_one_then_leave) == ["one"]
    assert closed == [True]


def test_empty_question_rejected(client: TestClient, chat: dict) -> None:
    assert ask(client, chat["token"], chat["conversation"]["id"], "").status_code == 422
