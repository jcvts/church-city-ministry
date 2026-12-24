from datetime import time
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.models import (
    MinistryProfileModel,
    MinistrySettingsModel,
    PagerModel,
    RecurringServiceScheduleModel,
    RoomModel,
    VolunteerModel,
)
from tests.api.test_main import api_client as api_client
from tests.api.test_main import create_authenticated_headers

PROFILE = "/api/ministry-profile"
ADMIN_PROFILE = "/api/admin/ministry-profile"
SETUP = "/api/admin/initial-setup"
COMPLETE = f"{SETUP}/complete"
IDENTITY = {
    "church_name": "Church City Arapiraca",
    "ministry_name": "Ministério Kids",
}


def seed_profile(db: Session) -> None:
    # This fixture uses metadata.create_all, not the real Alembic migration.
    db.add(MinistryProfileModel(id=1, **IDENTITY, setup_completed=False))
    db.add(MinistrySettingsModel(id=1, pager_required=True))
    db.commit()


def test_ministry_setup_access_authorization_and_validation(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    seed_profile(db)
    admin = create_authenticated_headers(db, role="admin")
    volunteer = create_authenticated_headers(db)

    public = client.get(PROFILE)
    assert public.status_code == 200
    assert public.json() == IDENTITY
    assert client.get("/api/environment").json() == {"environment": "production"}

    for headers, expected in (({}, 401), (volunteer, 403)):
        assert client.get(SETUP, headers=headers).status_code == expected
        assert (
            client.patch(ADMIN_PROFILE, headers=headers, json=IDENTITY).status_code
            == expected
        )
        assert (
            client.post(COMPLETE, headers=headers, json={"confirmed": True}).status_code
            == expected
        )

    for invalid in (
        {**IDENTITY, "church_name": " "},
        {**IDENTITY, "ministry_name": "x" * 121},
        {**IDENTITY, "setup_completed": True},
        {**IDENTITY, "pager_required": False},
        {**IDENTITY, "environment": "demo"},
        {"church_name": "Igreja"},
    ):
        assert (
            client.patch(ADMIN_PROFILE, headers=admin, json=invalid).status_code == 422
        )
    for invalid_confirmation in (False, "true", 1):
        assert (
            client.post(
                COMPLETE, headers=admin, json={"confirmed": invalid_confirmation}
            ).status_code
            == 422
        )
    assert client.get(PROFILE).json() == IDENTITY
    assert client.get(SETUP, headers=admin).json()["setup_completed"] is False


def test_setup_progress_completion_and_editing(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    seed_profile(db)
    admin = create_authenticated_headers(db, role="admin")
    assert client.get(SETUP, headers=admin).json() == {
        **IDENTITY,
        "setup_completed": False,
        "active_rooms": 0,
        "active_recurring_services": 0,
        "active_pagers": 0,
        "pager_required": True,
        "active_volunteers": 0,
        "active_volunteer_accounts": 0,
        "planned_assignments": 0,
    }

    updated = {"church_name": "Igreja da Cidade", "ministry_name": "Kids"}
    response = client.patch(
        ADMIN_PROFILE,
        headers=admin,
        json={"church_name": "  Igreja da Cidade  ", "ministry_name": " Kids "},
    )
    assert response.status_code == 200, response.text
    assert response.json() == updated
    assert client.get(PROFILE).json() == updated

    db.add_all(
        [
            RoomModel(id=uuid4(), name="Sala 1", is_active=True),
            RoomModel(id=uuid4(), name="Sala inativa", is_active=False),
            PagerModel(id=uuid4(), code="001", is_active=True),
            PagerModel(id=uuid4(), code="002", is_active=False),
            VolunteerModel(id=uuid4(), full_name="Voluntário Teste", is_active=True),
            RecurringServiceScheduleModel(
                name="Culto",
                weekday=6,
                starts_at=time(9),
                ends_at=time(11),
                is_active=True,
            ),
        ]
    )
    db.commit()
    create_authenticated_headers(db)
    status = client.get(SETUP, headers=admin).json()
    assert status == {
        **updated,
        "setup_completed": False,
        "active_rooms": 1,
        "active_recurring_services": 1,
        "active_pagers": 1,
        "pager_required": True,
        "active_volunteers": 1,
        "active_volunteer_accounts": 1,
        "planned_assignments": 0,
    }

    for _ in range(2):
        response = client.post(COMPLETE, headers=admin, json={"confirmed": True})
        assert response.status_code == 200, response.text
        assert response.json() == {"setup_completed": True}

    # Completing setup is independent of all optional registrations, and
    # subsequent identity updates must not reopen the first-run workflow.
    updated["ministry_name"] = "Ministério Infantil"
    assert client.patch(ADMIN_PROFILE, headers=admin, json=updated).status_code == 200
    assert client.get(PROFILE).json() == updated
    assert client.get(SETUP, headers=admin).json()["setup_completed"] is True
    db.expire_all()
    profile = db.get(MinistryProfileModel, 1)
    settings = db.get(MinistrySettingsModel, 1)
    assert profile is not None and profile.setup_completed
    assert settings is not None and settings.pager_required


def test_setup_can_be_completed_without_optional_registrations(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    seed_profile(db)
    admin = create_authenticated_headers(db, role="admin")
    response = client.post(COMPLETE, headers=admin, json={"confirmed": True})
    assert response.status_code == 200
    status = client.get(SETUP, headers=admin).json()
    assert status["setup_completed"] is True
    assert status["active_rooms"] == 0
    assert status["pager_required"] is True
    assert status["active_pagers"] == 0
