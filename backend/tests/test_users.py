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


def test_org_admin_creates_employee_who_can_log_in(client: TestClient) -> None:
    admin_token = signup(client)

    user = create_user(client, admin_token)

    assert user["role"] == "employee"
    employee_token = login(client, "emma@acme.example.com", "employee-pass")
    me = client.get("/auth/me", headers=auth(employee_token)).json()
    assert me["organization_id"] == user["organization_id"]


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


def test_employee_cannot_list_users(client: TestClient) -> None:
    admin_token = signup(client)
    create_user(client, admin_token)
    employee_token = login(client, "emma@acme.example.com", "employee-pass")

    assert client.get("/users", headers=auth(employee_token)).status_code == 403


def test_user_with_department(client: TestClient) -> None:
    admin_token = signup(client)
    hr = client.post("/departments", json={"name": "HR"}, headers=auth(admin_token)).json()

    user = create_user(client, admin_token, department_id=hr["id"])

    assert user["department_id"] == hr["id"]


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


def test_department_admin_sees_only_their_department(client: TestClient) -> None:
    admin_token = signup(client)
    hr = client.post("/departments", json={"name": "HR"}, headers=auth(admin_token)).json()
    it = client.post("/departments", json={"name": "IT"}, headers=auth(admin_token)).json()
    create_user(
        client,
        admin_token,
        email="hana@acme.example.com",
        role="department_admin",
        department_id=hr["id"],
    )
    create_user(client, admin_token, email="hal@acme.example.com", department_id=hr["id"])
    create_user(client, admin_token, email="ivan@acme.example.com", department_id=it["id"])
    hr_admin_token = login(client, "hana@acme.example.com", "employee-pass")

    emails = {u["email"] for u in client.get("/users", headers=auth(hr_admin_token)).json()}

    assert emails == {"hana@acme.example.com", "hal@acme.example.com"}


def test_duplicate_department_name_rejected(client: TestClient) -> None:
    admin_token = signup(client)
    client.post("/departments", json={"name": "HR"}, headers=auth(admin_token))

    response = client.post("/departments", json={"name": "HR"}, headers=auth(admin_token))

    assert response.status_code == 409
