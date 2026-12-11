from fastapi.testclient import TestClient

from tests.conftest import auth, login, signup


def create_user(client: TestClient, admin_token: str, **overrides: object) -> dict:
    payload = {
        "email": "emma@acme.example.com",
        "full_name": "Emma Employee",
        "password": "employee-pass",
        **overrides,
    }
    response = client.post("/users", json=payload, headers=auth(admin_token))
    assert response.status_code == 201, response.text
    return response.json()


def test_employee_cannot_create_users(client: TestClient) -> None:
    admin_token = signup(client)
    create_user(client, admin_token)
    employee_token = login(client, "emma@acme.example.com", "employee-pass")
    response = client.post(
        "/users",
        json={"email": "x@acme.example.com", "full_name": "X", "password": "password1"},
        headers=auth(employee_token),
    )
    assert response.status_code == 403


def test_cannot_use_another_orgs_department(client: TestClient) -> None:
    acme_token = signup(client)
    globex_token = signup(client, email="admin@globex.example.com", slug="globex")
    globex_hr = client.post("/departments", json={"name": "HR"}, headers=auth(globex_token)).json()
    response = client.post(
        "/users",
        json={
            "email": "spy@acme.example.com",
            "full_name": "Spy",
            "password": "password1",
            "department_id": globex_hr["id"],
        },
        headers=auth(acme_token),
    )
    assert response.status_code == 404


def test_users_list_only_shows_own_organization(client: TestClient) -> None:
    acme_token = signup(client)
    signup(client, email="admin@globex.example.com", slug="globex")
    create_user(client, acme_token)
    emails = {u["email"] for u in client.get("/users", headers=auth(acme_token)).json()}
    assert emails == {"admin@acme.example.com", "emma@acme.example.com"}
