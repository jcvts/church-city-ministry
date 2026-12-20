from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.test_main import api_client as api_client
from tests.api.test_main import create_authenticated_headers

INITIAL_PASSWORD = "initial-password-123"
RESET_PASSWORD = "reset-password-456"
OWN_PASSWORD = "own-password-789"


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _create_account(
    client: TestClient, admin: dict[str, str], username: str, role: str | None = None
) -> str:
    payload = {"username": username, "password": INITIAL_PASSWORD}
    if role is not None:
        payload["role"] = role

    response = client.post("/api/users", headers=admin, json=payload)
    assert response.status_code == 201, response.text
    account = response.json()
    assert account["username"] == username.strip()
    assert account["role"] == (role or "volunteer")
    assert account["is_active"] is True
    assert "password_hash" not in account
    return str(account["id"])


def test_admin_user_management_roles_and_profile(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    user_id = _create_account(client, admin, "gestao.usuario")
    _create_account(client, admin, "gestao.admin", "admin")
    volunteer = _login(client, "gestao.usuario", INITIAL_PASSWORD)

    assert client.get("/api/users", headers=volunteer).status_code == 403

    response = client.patch(
        f"/api/users/{user_id}",
        headers=admin,
        json={"username": "  Gestao.Alterado  ", "role": "admin"},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "id": user_id,
        "username": "Gestao.Alterado",
        "role": "admin",
        "is_active": True,
    }

    # The account role is read from the database even for previously issued tokens.
    assert client.get("/api/users", headers=volunteer).status_code == 200
    assert (
        client.patch(
            f"/api/users/{user_id}", headers=admin, json={"role": "volunteer"}
        ).status_code
        == 200
    )
    assert client.get("/api/users", headers=volunteer).status_code == 403
    assert (
        client.post(
            "/api/auth/login",
            json={"username": "gestao.usuario", "password": INITIAL_PASSWORD},
        ).status_code
        == 401
    )
    _login(client, "Gestao.Alterado", INITIAL_PASSWORD)

    response = client.patch(
        f"/api/users/{user_id}", headers=admin, json={"username": "GESTAO.ADMIN"}
    )
    assert response.status_code == 409
    for payload in ({}, {"username": " "}, {"role": "owner"}, {"role": None}):
        assert (
            client.patch(
                f"/api/users/{user_id}", headers=admin, json=payload
            ).status_code
            == 422
        )
    assert (
        client.patch(
            f"/api/users/{uuid4()}", headers=admin, json={"username": "missing"}
        ).status_code
        == 404
    )


def test_admin_user_management_preserves_administrator(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    result = client.get("/api/users", headers=admin)
    assert result.status_code == 200
    active = [
        user for user in result.json() if user["role"] == "admin" and user["is_active"]
    ]
    assert len(active) == 1
    original = active[0]["id"]

    for endpoint, payload in (
        (f"/api/users/{original}", {"role": "volunteer"}),
        (f"/api/users/{original}/status", {"is_active": False}),
    ):
        response = client.patch(endpoint, headers=admin, json=payload)
        assert response.status_code == 409
        assert (
            response.json()["detail"] == "Cannot remove the last active administrator"
        )

    second = _create_account(client, admin, "gestao.second", "admin")
    second_headers = _login(client, "gestao.second", INITIAL_PASSWORD)

    # An administrator cannot disable or demote their own account mid-session.
    assert (
        client.patch(
            f"/api/users/{original}/status", headers=admin, json={"is_active": False}
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/users/{original}", headers=admin, json={"role": "volunteer"}
        ).status_code
        == 409
    )

    assert (
        client.patch(
            f"/api/users/{original}/status",
            headers=second_headers,
            json={"is_active": False},
        ).status_code
        == 200
    )
    assert client.get("/api/users", headers=admin).status_code == 401
    assert (
        client.patch(
            f"/api/users/{second}/status",
            headers=second_headers,
            json={"is_active": False},
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/users/{original}/status",
            headers=second_headers,
            json={"is_active": True},
        ).status_code
        == 200
    )
    assert client.get("/api/users", headers=admin).status_code == 200


def test_admin_user_management_reset_and_own_password(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    user_id = _create_account(client, admin, "gestao.password")
    volunteer = _login(client, "gestao.password", INITIAL_PASSWORD)
    endpoint = f"/api/users/{user_id}/password"
    assert (
        client.patch(
            endpoint, headers=volunteer, json={"new_password": RESET_PASSWORD}
        ).status_code
        == 403
    )
    assert (
        client.patch(
            endpoint, headers=admin, json={"new_password": "short"}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            endpoint, headers=admin, json={"new_password": " " * 12}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            endpoint, headers=admin, json={"new_password": RESET_PASSWORD}
        ).status_code
        == 204
    )
    assert (
        client.post(
            "/api/auth/login",
            json={"username": "gestao.password", "password": INITIAL_PASSWORD},
        ).status_code
        == 401
    )
    volunteer = _login(client, "gestao.password", RESET_PASSWORD)
    assert (
        client.patch(
            "/api/users/me/password",
            headers=volunteer,
            json={"current_password": INITIAL_PASSWORD, "new_password": OWN_PASSWORD},
        ).status_code
        == 400
    )
    assert (
        client.patch(
            "/api/users/me/password",
            headers=volunteer,
            json={"current_password": RESET_PASSWORD, "new_password": OWN_PASSWORD},
        ).status_code
        == 204
    )
    _login(client, "gestao.password", OWN_PASSWORD)
    assert (
        client.patch(
            f"/api/users/{uuid4()}/password",
            headers=admin,
            json={"new_password": RESET_PASSWORD},
        ).status_code
        == 404
    )


@pytest.mark.parametrize(
    ("method", "suffix", "payload"),
    [
        (
            "POST",
            "",
            {"username": "blocked", "password": INITIAL_PASSWORD, "role": "admin"},
        ),
        ("PATCH", "/{id}", {"role": "admin"}),
        ("PATCH", "/{id}/status", {"is_active": False}),
        ("PATCH", "/{id}/password", {"new_password": RESET_PASSWORD}),
    ],
)
def test_admin_user_management_requires_admin(
    api_client: tuple[TestClient, Session],
    method: str,
    suffix: str,
    payload: dict[str, object],
) -> None:
    client, db = api_client
    volunteer = create_authenticated_headers(db, role="volunteer")
    endpoint = "/api/users" + suffix.format(id=uuid4())
    assert client.request(method, endpoint, json=payload).status_code in (401, 403)
    assert (
        client.request(method, endpoint, json=payload, headers=volunteer).status_code
        == 403
    )


def test_admin_volunteer_status_keeps_registration(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    volunteer = create_authenticated_headers(db, role="volunteer")
    result = client.post(
        "/api/volunteers", headers=admin, json={"full_name": "Gestão Voluntário"}
    )
    assert result.status_code == 201, result.text
    volunteer_id = result.json()["id"]
    endpoint = f"/api/volunteers/{volunteer_id}/status"
    assert (
        client.patch(endpoint, headers=volunteer, json={"is_active": False}).status_code
        == 403
    )
    assert (
        client.patch(endpoint, headers=admin, json={"is_active": "false"}).status_code
        == 422
    )

    for active in (False, True):
        result = client.patch(endpoint, headers=admin, json={"is_active": active})
        assert result.status_code == 200, result.text
        assert result.json()["is_active"] is active
        result = client.get("/api/volunteers", headers=admin)
        assert result.status_code == 200
        assert any(
            item["id"] == volunteer_id and item["is_active"] is active
            for item in result.json()
        )

    assert (
        client.patch(
            f"/api/volunteers/{uuid4()}/status",
            headers=admin,
            json={"is_active": False},
        ).status_code
        == 404
    )
