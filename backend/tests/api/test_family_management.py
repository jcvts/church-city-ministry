from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.models import (
    ChildGuardianModel,
    ChildModel,
    FamilyModel,
    GuardianModel,
)
from church_city_kids.infrastructure.persistence.repositories import (
    SqlAlchemyFamilyManagementRepository,
)
from tests.api.test_main import api_client as api_client
from tests.api.test_main import create_authenticated_headers


def _family_payload() -> dict[str, object]:
    return {
        "children": [
            {"full_name": "Alice Família", "birth_date": "2020-05-10"},
            {"full_name": "Bruno Família", "birth_date": "2022-03-11"},
        ],
        "guardians": [
            {
                "full_name": "Ana Recepção",
                "phone": "(82) 98765-4321",
                "relationship": "Mãe",
                "authorized_pickup": True,
            },
            {
                "full_name": "Carlos Recepção",
                "phone": None,
                "relationship": "Tio",
                "authorized_pickup": False,
            },
        ],
    }


@pytest.mark.parametrize("role", ["admin", "volunteer"])
def test_family_management_create_search_and_add_members(
    api_client: tuple[TestClient, Session], role: str
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role=role)
    response = client.post("/api/families", json=_family_payload(), headers=headers)
    assert response.status_code == 201, response.text
    family = response.json()
    family_id = family["id"]
    children = {item["full_name"]: item for item in family["children"]}
    guardians = {item["full_name"]: item for item in family["guardians"]}
    assert len(children) == len(guardians) == 2
    assert guardians["Ana Recepção"]["authorized_pickup"] is True
    assert guardians["Carlos Recepção"]["authorized_pickup"] is False

    for query in ["alice", "ana recepção", "(82) 98765-4321"]:
        response = client.get(
            "/api/families/search", params={"q": query}, headers=headers
        )
        assert response.status_code == 200, response.text
        assert [item["id"] for item in response.json()] == [family_id]

    response = client.get(f"/api/families/{family_id}", headers=headers)
    assert response.status_code == 200
    assert "authorized_pickup" not in response.json()["guardians"][0]

    response = client.get(
        f"/api/families/{family_id}",
        params={"include_permissions": "true"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json() == family

    response = client.post(
        f"/api/families/{family_id}/children",
        json={"full_name": "Caio Família", "birth_date": "2024-06-01"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    child_id = response.json()["id"]
    assert response.json()["family_id"] == family_id

    response = client.post(
        f"/api/families/{family_id}/guardians",
        json={
            "full_name": "Beatriz Recepção",
            "relationship": "Avó",
            "authorized_pickup": True,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    third_guardian = response.json()["guardian_id"]

    response = client.get(f"/api/children/{child_id}", headers=headers)
    assert response.status_code == 200
    child_guardians = {
        item["id"]: item["authorized_pickup"] for item in response.json()["guardians"]
    }
    assert child_guardians == {
        guardians["Ana Recepção"]["id"]: True,
        guardians["Carlos Recepção"]["id"]: False,
        third_guardian: True,
    }

    db.expire_all()
    assert len(db.scalars(select(FamilyModel)).all()) == 1
    assert len(db.scalars(select(ChildModel)).all()) == 3
    assert len(db.scalars(select(GuardianModel)).all()) == 3
    assert len(db.scalars(select(ChildGuardianModel)).all()) == 9


def test_family_management_preserves_legacy_restrictions(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")
    response = client.post("/api/families", json=_family_payload(), headers=headers)
    assert response.status_code == 201, response.text
    family = response.json()
    family_id = family["id"]
    guardian_id = next(
        item["id"]
        for item in family["guardians"]
        if item["full_name"] == "Ana Recepção"
    )
    original_children = [item["id"] for item in family["children"]]

    # Legacy per-child authorization must not be silently broadened.
    response = client.patch(
        f"/api/children/{original_children[0]}/guardians/{guardian_id}",
        json={"authorized_pickup": False},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    response = client.get(
        f"/api/families/{family_id}?include_permissions=true", headers=headers
    )
    profile = next(
        item for item in response.json()["guardians"] if item["id"] == guardian_id
    )
    assert profile["authorization_mixed"] is True
    assert profile["authorized_pickup"] is False

    response = client.post(
        f"/api/families/{family_id}/children",
        json={"full_name": "Davi Família", "birth_date": "2023-02-01"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    sibling_id = response.json()["id"]

    def permissions() -> dict[str, bool]:
        db.expire_all()
        links = db.scalars(
            select(ChildGuardianModel).where(
                ChildGuardianModel.guardian_id == UUID(guardian_id)
            )
        ).all()
        return {str(link.child_id): link.authorized_pickup for link in links}

    assert permissions() == {
        original_children[0]: False,
        original_children[1]: True,
        sibling_id: False,
    }

    response = client.patch(
        f"/api/families/{family_id}/guardians/{guardian_id}/permissions",
        json={"authorized_pickup": True},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert permissions() == {
        child_id: True for child_id in [*original_children, sibling_id]
    }

    response = client.post(
        "/api/children",
        json={
            "child_name": "Outra família",
            "birth_date": "2020-06-01",
            "guardian_name": "Responsável de outra família",
            "guardian_phone": None,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    other_family_id = response.json()["family_id"]

    for invalid_family_id in [str(uuid4()), other_family_id]:
        response = client.patch(
            f"/api/families/{invalid_family_id}/guardians/{guardian_id}/permissions",
            json={"authorized_pickup": True},
            headers=headers,
        )
        assert response.status_code == 404


def test_family_management_status_and_inactive_family(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    volunteer = create_authenticated_headers(db, role="volunteer")
    response = client.post("/api/families", json=_family_payload(), headers=volunteer)
    assert response.status_code == 201, response.text
    family = response.json()
    family_id = family["id"]
    child_id = family["children"][0]["id"]
    guardian_id = family["guardians"][0]["id"]

    for url in [
        f"/api/admin/children/{child_id}/status",
        f"/api/admin/guardians/{guardian_id}/status",
        f"/api/families/{family_id}",
    ]:
        response = client.patch(url, json={"is_active": False}, headers=volunteer)
        assert response.status_code == 403, response.text

    for url in [
        f"/api/admin/children/{child_id}/status",
        f"/api/admin/guardians/{guardian_id}/status",
        f"/api/families/{family_id}",
    ]:
        response = client.patch(url, json={"is_active": False}, headers=admin)
        assert response.status_code == 200, response.text

    response = client.get(
        f"/api/families/{family_id}?include_permissions=true", headers=admin
    )
    result = response.json()
    assert result["is_active"] is False
    assert (
        next(item for item in result["children"] if item["id"] == child_id)["is_active"]
        is False
    )
    assert (
        next(item for item in result["guardians"] if item["id"] == guardian_id)[
            "is_active"
        ]
        is False
    )

    response = client.post(
        f"/api/families/{family_id}/children",
        json={"full_name": "Novo irmão", "birth_date": "2023-03-01"},
        headers=volunteer,
    )
    assert response.status_code == 409, response.text
    response = client.patch(
        f"/api/families/{family_id}", json={"is_active": True}, headers=admin
    )
    assert response.status_code == 200


def test_family_management_registration_rollback(
    api_client: tuple[TestClient, Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")

    def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Simulated persistence failure")

    monkeypatch.setattr(
        SqlAlchemyFamilyManagementRepository, "add_child_guardian", fail
    )
    response = client.post("/api/families", json=_family_payload(), headers=headers)
    assert response.status_code == 500
    db.expire_all()
    assert db.scalars(select(FamilyModel)).all() == []
    assert db.scalars(select(ChildModel)).all() == []
    assert db.scalars(select(GuardianModel)).all() == []
    assert db.scalars(select(ChildGuardianModel)).all() == []


def test_family_management_rejects_invalid_inputs_and_unauthenticated_requests(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    assert client.get("/api/families/search").status_code == 401
    assert client.post("/api/families", json=_family_payload()).status_code == 401
    headers = create_authenticated_headers(db, role="volunteer")

    for payload in [
        {"children": [], "guardians": []},
        {
            "children": [{"full_name": " ", "birth_date": "2020-01-01"}],
            "guardians": [{"full_name": "Responsável", "authorized_pickup": True}],
        },
        {
            "children": [{"full_name": "Criança", "birth_date": "2020-01-01"}],
            "guardians": [{"full_name": "Responsável", "authorized_pickup": "true"}],
        },
    ]:
        response = client.post("/api/families", json=payload, headers=headers)
        assert response.status_code == 422, response.text

    assert db.scalars(select(FamilyModel)).all() == []
