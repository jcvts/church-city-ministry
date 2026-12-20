import base64
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.models import (
    ChildModel,
    ChildPhotoModel,
    FamilyModel,
    UserModel,
)
from tests.api.test_main import api_client as api_client
from tests.api.test_main import create_authenticated_headers


def _photo(color: str, *, consent: bool = True) -> dict[str, object]:
    output = BytesIO()
    Image.new("RGB", (60, 60), color).save(output, format="PNG")
    return {
        "image_base64": base64.b64encode(output.getvalue()).decode("ascii"),
        "consent_confirmed": consent,
    }


def _family() -> dict[str, object]:
    return {
        "children": [
            {
                "full_name": "Zeca Teste",
                "birth_date": "2020-05-10",
                "photo": _photo("red"),
            },
            {
                "full_name": "Ana Teste",
                "birth_date": "2022-03-11",
                "photo": _photo("blue"),
            },
            {"full_name": "Bia Teste", "birth_date": "2023-01-01"},
        ],
        "guardians": [{"full_name": "Responsavel Teste", "authorized_pickup": True}],
    }


@pytest.mark.parametrize("role", ["admin", "volunteer"])
def test_child_photo_lifecycle(
    api_client: tuple[TestClient, Session], role: str
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role=role)
    response = client.post("/api/families", json=_family(), headers=headers)
    assert response.status_code == 201, response.text
    profile = response.json()
    children = {child["full_name"]: child["id"] for child in profile["children"]}
    assert "image_base64" not in response.text

    def photo_url(name: str) -> str:
        return f"/api/children/{children[name]}/photo"

    assert client.get(photo_url("Zeca Teste")).status_code == 401
    assert client.get(photo_url("Bia Teste"), headers=headers).status_code == 404
    for name, channel in [("Zeca Teste", 0), ("Ana Teste", 2)]:
        response = client.get(photo_url(name), headers=headers)
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["cache-control"] == "private, no-store"
        with Image.open(BytesIO(response.content)) as image:
            rgb = image.convert("RGB")
            pixel = rgb.getpixel((20, 20))
            assert isinstance(pixel, tuple)
            assert pixel[channel] > 230
        db.expire_all()
        model = db.get(ChildPhotoModel, UUID(children[name]))
        assert model is not None
        assert model.consent_recorded_at is not None
        assert db.get(UserModel, model.consent_recorded_by_user_id) is not None

    child_url = f"/api/children/{children['Zeca Teste']}"
    original = client.get(photo_url("Zeca Teste"), headers=headers).content
    response = client.patch(
        child_url, json={"full_name": "Zeca Editado"}, headers=headers
    )
    assert response.status_code == 200, response.text
    assert client.get(photo_url("Zeca Teste"), headers=headers).content == original

    response = client.patch(
        child_url,
        json={"full_name": "Não deve salvar", "photo": _photo("green", consent=False)},
        headers=headers,
    )
    assert response.status_code == 422, response.text
    assert client.get(child_url, headers=headers).json()["full_name"] == "Zeca Editado"
    assert client.get(photo_url("Zeca Teste"), headers=headers).content == original

    response = client.patch(child_url, json={"photo": _photo("green")}, headers=headers)
    assert response.status_code == 200, response.text
    replacement = client.get(photo_url("Zeca Teste"), headers=headers).content
    assert replacement != original
    response = client.patch(child_url, json={"photo": None}, headers=headers)
    assert response.status_code == 200, response.text
    assert client.get(photo_url("Zeca Teste"), headers=headers).status_code == 404
    assert client.get(photo_url("Ana Teste"), headers=headers).status_code == 200
    db.expire_all()
    assert db.get(ChildPhotoModel, UUID(children["Zeca Teste"])) is None
    assert (
        client.patch(
            f"/api/children/{uuid4()}", json={"photo": None}, headers=headers
        ).status_code
        == 404
    )

    response = client.post(
        f"/api/families/{profile['id']}/children",
        json={
            "full_name": "Irmao Teste",
            "birth_date": "2024-01-01",
            "photo": _photo("red"),
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert (
        client.get(
            f"/api/children/{response.json()['id']}/photo", headers=headers
        ).status_code
        == 200
    )


def test_photo_invalid_family_does_not_persist_any_members(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    response = client.post(
        "/api/families",
        json={
            "children": [
                {
                    "full_name": "Primeira",
                    "birth_date": "2020-01-01",
                    "photo": _photo("red"),
                },
                {
                    "full_name": "Segunda",
                    "birth_date": "2021-01-01",
                    "photo": {
                        "image_base64": "aW52YWxpZA==",
                        "consent_confirmed": True,
                    },
                },
            ],
            "guardians": [
                {"full_name": "Responsavel Teste", "authorized_pickup": True}
            ],
        },
        headers=headers,
    )
    assert response.status_code == 422, response.text
    db.expire_all()
    assert not db.scalars(select(FamilyModel)).all()
    assert not db.scalars(select(ChildModel)).all()
    assert not db.scalars(select(ChildPhotoModel)).all()


def test_legacy_registration_accepts_optional_photo(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    response = client.post(
        "/api/children",
        json={
            "child_name": "Cadastro Legado",
            "birth_date": "2021-03-01",
            "guardian_name": "Responsavel Teste",
            "photo": _photo("blue"),
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert (
        client.get(
            f"/api/children/{response.json()['child_id']}/photo", headers=headers
        ).status_code
        == 200
    )
