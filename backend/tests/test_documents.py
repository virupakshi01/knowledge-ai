from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import add_department, add_user, auth, signup


def upload(
    client: TestClient,
    token: str,
    filename: str = "leave-policy.txt",
    content: bytes = b"Employees get 25 days of leave.",
    **form: str,
):
    return client.post(
        "/documents",
        files={"file": (filename, content, "text/plain")},
        data=form,
        headers=auth(token),
    )


@pytest.fixture
def org(client: TestClient) -> dict[str, str]:
    """Acme with HR and IT departments, an admin, an HR admin and two employees."""
    admin = signup(client)
    hr = add_department(client, admin, "HR")
    it = add_department(client, admin, "IT")
    return {
        "admin": admin,
        "hr": hr,
        "it": it,
        "hr_admin": add_user(client, admin, "hana@acme.example.com", "department_admin", hr),
        "hr_employee": add_user(client, admin, "hal@acme.example.com", department_id=hr),
        "it_employee": add_user(client, admin, "ivan@acme.example.com", department_id=it),
    }


def test_admin_uploads_and_employee_downloads(client: TestClient, org: dict[str, str]) -> None:
    response = upload(client, org["admin"], title="Leave policy")

    assert response.status_code == 201, response.text
    document = response.json()
    assert document["title"] == "Leave policy"
    assert document["version"] == 1
    assert document["visibility"] == "all_staff"
    assert document["content_type"] == "text/plain"
    assert document["size_bytes"] == len(b"Employees get 25 days of leave.")

    download = client.get(f"/documents/{document['id']}/download", headers=auth(org["it_employee"]))
    assert download.status_code == 200
    assert download.content == b"Employees get 25 days of leave."
    assert "leave-policy.txt" in download.headers["content-disposition"]


def test_file_is_saved_in_storage_folder(
    client: TestClient, org: dict[str, str], storage_dir: Path
) -> None:
    upload(client, org["admin"])

    saved = list(storage_dir.rglob("*.txt"))
    assert len(saved) == 1
    assert saved[0].name == "v1-leave-policy.txt"


def test_department_document_only_visible_to_that_department(
    client: TestClient, org: dict[str, str]
) -> None:
    document = upload(client, org["admin"], visibility="department", department_id=org["hr"]).json()
    url = f"/documents/{document['id']}"

    assert client.get(url, headers=auth(org["hr_employee"])).status_code == 200
    assert client.get(url, headers=auth(org["it_employee"])).status_code == 404
    assert client.get(f"{url}/download", headers=auth(org["it_employee"])).status_code == 404

    hr_list = client.get("/documents", headers=auth(org["hr_employee"])).json()
    it_list = client.get("/documents", headers=auth(org["it_employee"])).json()
    assert [d["id"] for d in hr_list] == [document["id"]]
    assert it_list == []


def test_other_organization_cannot_see_document(client: TestClient, org: dict[str, str]) -> None:
    document = upload(client, org["admin"]).json()
    globex_admin = signup(client, email="admin@globex.example.com", slug="globex")

    response = client.get(f"/documents/{document['id']}", headers=auth(globex_admin))

    assert response.status_code == 404
    assert client.get("/documents", headers=auth(globex_admin)).json() == []


def test_employee_cannot_upload(client: TestClient, org: dict[str, str]) -> None:
    assert upload(client, org["hr_employee"]).status_code == 403


def test_department_admin_uploads_only_to_own_department(
    client: TestClient, org: dict[str, str]
) -> None:
    own = upload(client, org["hr_admin"], visibility="department")
    other = upload(client, org["hr_admin"], visibility="department", department_id=org["it"])

    assert own.status_code == 201
    assert own.json()["department_id"] == org["hr"]  # defaulted to the admin's department
    assert other.status_code == 403


def test_department_visibility_needs_department(client: TestClient, org: dict[str, str]) -> None:
    response = upload(client, org["admin"], visibility="department")

    assert response.status_code == 400


def test_rejects_unsupported_file_type(client: TestClient, org: dict[str, str]) -> None:
    response = upload(client, org["admin"], filename="virus.exe", content=b"MZ...")

    assert response.status_code == 415


def test_rejects_file_too_large(
    client: TestClient, org: dict[str, str], storage_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)

    response = upload(client, org["admin"], content=b"x" * (1024 * 1024 + 1))

    assert response.status_code == 413
    assert list(storage_dir.rglob("*.txt")) == []  # partial file cleaned up


def test_filename_is_sanitized(client: TestClient, org: dict[str, str]) -> None:
    response = upload(client, org["admin"], filename="../../My Policy (v2).TXT")

    assert response.json()["filename"] == "My_Policy_v2.txt"


def test_new_version_replaces_file(
    client: TestClient, org: dict[str, str], storage_dir: Path
) -> None:
    document = upload(client, org["admin"]).json()

    response = client.put(
        f"/documents/{document['id']}/file",
        files={"file": ("leave-policy.txt", b"Now 30 days.", "text/plain")},
        headers=auth(org["admin"]),
    )

    assert response.status_code == 200
    assert response.json()["version"] == 2
    download = client.get(f"/documents/{document['id']}/download", headers=auth(org["admin"]))
    assert download.content == b"Now 30 days."
    assert [p.name for p in storage_dir.rglob("*.txt")] == ["v2-leave-policy.txt"]


def test_delete_removes_row_and_file(
    client: TestClient, org: dict[str, str], storage_dir: Path
) -> None:
    document = upload(client, org["admin"]).json()

    response = client.delete(f"/documents/{document['id']}", headers=auth(org["admin"]))

    assert response.status_code == 204
    assert client.get(f"/documents/{document['id']}", headers=auth(org["admin"])).status_code == 404
    assert list(storage_dir.rglob("*.txt")) == []


def test_employee_cannot_delete(client: TestClient, org: dict[str, str]) -> None:
    document = upload(client, org["admin"]).json()

    response = client.delete(f"/documents/{document['id']}", headers=auth(org["hr_employee"]))

    assert response.status_code == 403
