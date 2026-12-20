from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.models import (
    RoomModel,
    ServiceModel,
    SessionModel,
    UserModel,
    VolunteerAssignmentModel,
    VolunteerModel,
    VolunteerParticipationModel,
)
from tests.api.test_main import api_client as api_client
from tests.api.test_main import create_authenticated_headers

URL = "/api/admin/volunteer-statistics"


def test_statistics_requires_admin_and_valid_filters(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    params = {"start_date": "2026-10-01", "end_date": "2026-10-31"}
    assert client.get(URL, params=params).status_code == 401
    volunteer = create_authenticated_headers(db, role="volunteer")
    assert client.get(URL, headers=volunteer, params=params).status_code == 403
    admin = create_authenticated_headers(db, role="admin")
    invalid = [
        {**params, "end_date": "2026-09-30"},
        {**params, "role": "unknown"},
        {**params, "role": "reception", "room_id": str(uuid4())},
        {**params, "volunteer_id": "unknown"},
    ]
    for query in invalid:
        assert client.get(URL, params=query, headers=admin).status_code == 422
    response = client.get(URL, params=params, headers=admin)
    assert response.status_code == 200
    assert response.json()["confirmed_participations"] == 0


def test_statistics_counts_service_date_and_preserves_inactive_history(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="admin")
    user_id = db.scalar(select(UserModel.id))
    assert user_id is not None
    room_id = uuid4()
    ana, beatriz, clara = uuid4(), uuid4(), uuid4()
    db.add(
        RoomModel(
            id=room_id, name="Sala 1", is_active=False, min_age_years=3, max_age_years=5
        )
    )
    db.add_all(
        [
            VolunteerModel(id=ana, full_name="Ana", is_active=True),
            VolunteerModel(id=beatriz, full_name="Beatriz", is_active=False),
            VolunteerModel(id=clara, full_name="Clara", is_active=True),
        ]
    )
    db.flush()

    day = date(2026, 10, 1)

    def service(offset: int, cancelled: bool = False) -> tuple[UUID, UUID]:
        service_id, session_id = uuid4(), uuid4()
        db.add(
            ServiceModel(
                id=service_id,
                name="Culto",
                starts_at=datetime.combine(day + timedelta(days=offset), time(18)),
                ends_at=None,
                is_cancelled=cancelled,
            )
        )
        db.flush()
        db.add(
            SessionModel(
                id=session_id,
                service_id=service_id,
                room_id=room_id,
                name="Sala 1",
                min_age_years=3,
                max_age_years=5,
                status="closed",
            )
        )
        db.flush()
        return service_id, session_id

    def plan(
        volunteer_id: UUID,
        service_id: UUID,
        session_id: UUID | None,
    ) -> None:
        db.add(
            VolunteerAssignmentModel(
                id=uuid4(),
                service_id=service_id,
                session_id=session_id,
                volunteer_id=volunteer_id,
                role="Teacher" if session_id is not None else "reception",
            )
        )

    def confirm(
        volunteer_id: UUID,
        service_id: UUID,
        session_id: UUID | None,
    ) -> None:
        db.add(
            VolunteerParticipationModel(
                id=uuid4(),
                service_id=service_id,
                session_id=session_id,
                volunteer_id=volunteer_id,
                role="monitor" if session_id is not None else "reception",
                # Administrative confirmation occurs after the report period.
                confirmed_at=datetime(2026, 12, 1, 9),
                confirmed_by_user_id=user_id,
            )
        )

    first, room_first = service(0)
    last, room_last = service(30)
    cancelled, room_cancelled = service(10, cancelled=True)
    outside, room_outside = service(31)
    plan(ana, first, room_first)
    plan(clara, first, None)
    confirm(beatriz, first, room_first)
    confirm(clara, first, None)
    confirm(beatriz, last, room_last)
    plan(ana, cancelled, room_cancelled)
    confirm(ana, outside, room_outside)
    db.commit()

    params = {"start_date": "2026-10-01", "end_date": "2026-10-31"}

    def report(**filters: str) -> dict[str, Any]:
        response = client.get(URL, params={**params, **filters}, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    result = report()
    assert result["planned_assignments"] == 2
    assert result["confirmed_participations"] == 3
    assert result["unique_volunteers"] == 2
    assert result["services_with_participation"] == 2
    assert [x["label"] for x in result["by_volunteer"]] == [
        "Ana",
        "Beatriz (inativo)",
        "Clara",
    ]
    assert [x["confirmed"] for x in result["by_volunteer"]] == [0, 2, 1]
    assert [x["confirmed"] for x in result["by_month"]] == [3]
    assert len(result["participations"]) == 3
    assert {x["service_id"] for x in result["participations"]} == {
        str(first),
        str(last),
    }
    assert report(role="reception")["confirmed_participations"] == 1
    assert report(room_id=str(room_id))["confirmed_participations"] == 2
    personal = report(volunteer_id=str(beatriz), role="monitor")
    assert personal["confirmed_participations"] == 2
    assert personal["planned_assignments"] == 0
    assert personal["unique_volunteers"] == 1
    assert any(
        x["id"] == str(beatriz) and not x["is_active"]
        for x in result["volunteer_options"]
    )
    assert any(
        x["id"] == str(room_id) and not x["is_active"] for x in result["room_options"]
    )
    # Consultation must not materialize recurring services or change the roster.
    assert len(db.scalars(select(ServiceModel)).all()) == 4
    assert len(db.scalars(select(VolunteerAssignmentModel)).all()) == 3
    assert len(db.scalars(select(VolunteerParticipationModel)).all()) == 4
