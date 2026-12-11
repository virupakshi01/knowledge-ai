from fastapi.testclient import TestClient

from tests.conftest import auth, login, signup


def test_signup_creates_org_admin(client: TestClient) -> None:
    token = signup(client)
    response = client.get("/auth/me", headers=auth(token))
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "org_admin"
    assert "hashed_password" not in body


def test_signup_rejects_duplicate_email(client: TestClient) -> None:
    signup(client)
    response = client.post(
        "/auth/signup",
        json={
            "organization_name": "Other",
            "organization_slug": "other",
            "full_name": "Someone",
            "email": "ADMIN@acme.example.com",
            "password": "another-pass",
        },
    )
    assert response.status_code == 409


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


def test_me_requires_token(client: TestClient) -> None:
    assert client.get("/auth/me").status_code == 401
