from fastapi.testclient import TestClient

from tests.conftest import auth, login, signup


def test_signup_creates_org_admin(client: TestClient) -> None:
    token = signup(client)

    response = client.get("/auth/me", headers=auth(token))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "admin@acme.example.com"
    assert body["role"] == "org_admin"
    assert "hashed_password" not in body  # never leaks out of the API


def test_signup_rejects_duplicate_email(client: TestClient) -> None:
    signup(client)

    response = client.post(
        "/auth/signup",
        json={
            "organization_name": "Other",
            "organization_slug": "other",
            "full_name": "Someone",
            "email": "ADMIN@acme.example.com",  # same email, different case
            "password": "another-pass",
        },
    )

    assert response.status_code == 409


def test_signup_validates_input(client: TestClient) -> None:
    response = client.post(
        "/auth/signup",
        json={
            "organization_name": "Acme",
            "organization_slug": "Not A Slug!",
            "full_name": "Ada",
            "email": "not-an-email",
            "password": "short",
        },
    )

    assert response.status_code == 422  # Pydantic rejected it before our code ran


def test_login_with_correct_password(client: TestClient) -> None:
    signup(client)

    token = login(client, "admin@acme.example.com", "s3cret-pass")

    assert client.get("/auth/me", headers=auth(token)).status_code == 200


def test_login_with_wrong_password(client: TestClient) -> None:
    signup(client)

    response = client.post(
        "/auth/login", data={"username": "admin@acme.example.com", "password": "wrong-pass"}
    )

    assert response.status_code == 401


def test_login_with_unknown_email(client: TestClient) -> None:
    response = client.post(
        "/auth/login", data={"username": "nobody@acme.example.com", "password": "whatever1"}
    )

    assert response.status_code == 401


def test_me_requires_token(client: TestClient) -> None:
    assert client.get("/auth/me").status_code == 401


def test_me_rejects_bad_token(client: TestClient) -> None:
    assert client.get("/auth/me", headers=auth("not-a-real-token")).status_code == 401
