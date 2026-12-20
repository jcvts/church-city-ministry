from datetime import date, datetime, time, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.models import (
    RecurringServiceScheduleModel,
    RoomModel,
    ServiceModel,
    SessionModel,
    VolunteerAssignmentModel,
    VolunteerModel,
    VolunteerParticipationModel,
)
from tests.api.test_main import api_client as api_client
from tests.api.test_main import create_authenticated_headers


def _service(db: Session, offset: int = 0) -> tuple[UUID, UUID, UUID]:
    service_id = uuid4()
    db.add(
        ServiceModel(
            id=service_id,
            name="Culto Escala Teste",
            starts_at=datetime.combine(date.today() + timedelta(days=offset), time(18)),
            ends_at=None,
        )
    )
    db.flush()
    sessions: list[UUID] = []
    for _ in range(2):
        room_id = uuid4()
        session_id = uuid4()
        db.add(
            RoomModel(
                id=room_id,
                name=f"Sala {room_id}",
                is_active=True,
                min_age_years=3,
                max_age_years=5,
            )
        )
        db.flush()
        db.add(
            SessionModel(
                id=session_id,
                service_id=service_id,
                room_id=room_id,
                name=f"Sala {room_id}",
                min_age_years=3,
                max_age_years=5,
                status="scheduled",
            )
        )
        sessions.append(session_id)
    db.commit()
    return service_id, sessions[0], sessions[1]


def _person(db: Session, name: str, active: bool = True) -> UUID:
    volunteer_id = uuid4()
    db.add(VolunteerModel(id=volunteer_id, full_name=name, is_active=active))
    db.commit()
    return volunteer_id


def _url(service_id: UUID | str) -> str:
    return f"/api/services/{service_id}/volunteer-schedule"


@pytest.mark.parametrize("role", ["admin", "volunteer"])
def test_schedule_planned_and_effective_stay_independent(
    api_client: tuple[TestClient, Session], role: str
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role=role)
    service, room_a, room_b = _service(db)
    first = _person(db, "Ana")
    second = _person(db, "Beatriz")
    substitute = _person(db, "Clara")
    url = _url(service)

    def save(kind: str, volunteer: UUID, room: UUID | None) -> None:
        response = client.put(
            f"{url}/{kind}/{volunteer}",
            headers=headers,
            json={
                "role": "monitor" if room else "reception",
                "session_id": str(room) if room else None,
            },
        )
        assert response.status_code == 200, response.text

    assert client.get(url).status_code == 401
    save("planned", first, room_a)
    save("planned", second, None)
    data = client.get(url, headers=headers).json()
    assert len(data["planned"]) == 2
    assert data["actual"] == []
    assert data["can_edit_plan"] and data["can_edit_actual"]
    assert data["planned"][1]["role"] == "reception"
    assert data["planned"][1]["session_id"] is None
    assert len(data["rooms"]) == 2

    # Legacy clients still see the same assignments and reject duplicate roles.
    response = client.get(f"/api/services/{service}/volunteers", headers=headers)
    assert response.status_code == 200
    assert any(item["session_id"] is None for item in response.json())
    response = client.post(
        f"/api/sessions/{room_a}/volunteers",
        headers=headers,
        json={"volunteer_id": str(second)},
    )
    assert response.status_code == 409

    save("actual", substitute, room_a)
    save("actual", second, None)
    save("planned", first, room_b)
    # Repeating the same PUT is idempotent.
    save("planned", first, room_b)
    data = client.get(url, headers=headers).json()
    assert len(data["planned"]) == 2
    assert {item["volunteer_id"] for item in data["actual"]} == {
        str(second),
        str(substitute),
    }
    assert data["planned"][0]["session_id"] == str(room_b)
    assert all(item["confirmed_at"] for item in data["actual"])
    assert all(item["confirmed_by_user_id"] for item in data["actual"])

    # Removing the planned member must not erase that person's actual activity.
    assert client.delete(f"{url}/planned/{second}", headers=headers).status_code == 204
    data = client.get(url, headers=headers).json()
    assert len(data["planned"]) == 1
    assert len(data["actual"]) == 2
    save("actual", substitute, room_b)
    assert client.delete(f"{url}/actual/{second}", headers=headers).status_code == 204
    db.expire_all()
    actual = db.scalars(select(VolunteerParticipationModel)).all()
    assert len(actual) == 1 and actual[0].session_id == room_b
    assert db.get(VolunteerModel, second) is not None
    assert len(db.scalars(select(VolunteerAssignmentModel)).all()) == 1


def test_advance_planning_and_historical_correction_permissions(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    worker = create_authenticated_headers(db, role="volunteer")
    future, room, _ = _service(db, 2)
    past, past_room, _ = _service(db, -2)
    volunteer = _person(db, "Escalada")
    payload = {"role": "monitor", "session_id": str(room)}
    future_url = _url(future)
    plan_url = f"{future_url}/planned/{volunteer}"
    assert client.get(future_url, headers=worker).status_code == 200
    assert client.put(plan_url, headers=worker, json=payload).status_code == 403
    assert (
        client.post(
            f"/api/sessions/{room}/volunteers",
            headers=worker,
            json={"volunteer_id": str(volunteer)},
        ).status_code
        == 403
    )
    assert client.put(plan_url, headers=admin, json=payload).status_code == 200
    assert client.delete(plan_url, headers=worker).status_code == 403
    assert (
        client.put(
            f"{future_url}/actual/{volunteer}", headers=admin, json=payload
        ).status_code
        == 409
    )

    response = client.get(f"/api/services/{future}/volunteers", headers=admin)
    assignment_id = response.json()[0]["assignment_id"]
    assert (
        client.delete(
            f"/api/volunteer-assignments/{assignment_id}", headers=worker
        ).status_code
        == 403
    )

    past_url = _url(past)
    payload = {"role": "monitor", "session_id": str(past_room)}
    assert (
        client.put(
            f"{past_url}/planned/{volunteer}", headers=admin, json=payload
        ).status_code
        == 409
    )
    assert (
        client.put(
            f"{past_url}/actual/{volunteer}", headers=worker, json=payload
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"{past_url}/actual/{volunteer}", headers=admin, json=payload
        ).status_code
        == 200
    )
    past_data = client.get(past_url, headers=admin).json()
    assert not past_data["can_edit_plan"] and past_data["can_edit_actual"]
    assert past_data["planned"] == [] and len(past_data["actual"]) == 1


def test_invalid_assignment_requests_do_not_change_schedule(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="admin")
    service, room, _ = _service(db)
    _, foreign_room, _ = _service(db)
    volunteer = _person(db, "Ativo")
    inactive = _person(db, "Inativo", False)
    url = _url(service)
    for body, expected in [
        ({"role": "reception", "session_id": str(room)}, 422),
        ({"role": "monitor"}, 422),
        ({"role": "teacher", "session_id": str(room)}, 422),
        ({"role": "monitor", "session_id": str(foreign_room)}, 404),
        ({"role": "monitor", "session_id": str(uuid4())}, 404),
    ]:
        response = client.put(f"{url}/planned/{volunteer}", headers=headers, json=body)
        assert response.status_code == expected, response.text
    assert (
        client.put(
            f"{url}/planned/{inactive}", headers=headers, json={"role": "reception"}
        ).status_code
        == 409
    )
    model = db.get(SessionModel, room)
    assert model is not None
    model.status = "cancelled"
    db.commit()
    assert (
        client.put(
            f"{url}/actual/{volunteer}",
            headers=headers,
            json={"role": "monitor", "session_id": str(room)},
        ).status_code
        == 409
    )
    assert client.get(url, headers=headers).json()["planned"] == []
    assert client.get(url, headers=headers).json()["actual"] == []


def test_range_materializes_once_and_cancellation_respects_actual_activity(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    volunteer_headers = create_authenticated_headers(db, role="volunteer")
    today = date.today()
    db.add(
        RoomModel(
            id=uuid4(),
            name="Sala Escala",
            is_active=True,
            min_age_years=3,
            max_age_years=5,
        )
    )
    schedule = RecurringServiceScheduleModel(
        name="Culto planejamento",
        frequency="daily",
        start_date=today - timedelta(days=1),
        weekday=None,
        day_of_month=None,
        starts_at=time(18),
        ends_at=time(20),
        is_active=True,
    )
    db.add(schedule)
    db.commit()
    schedule_id = schedule.id
    volunteer = _person(db, "Recepção teste")
    endpoint = "/api/admin/volunteer-schedule/services"
    params = {
        "start_date": (today - timedelta(days=1)).isoformat(),
        "end_date": (today + timedelta(days=2)).isoformat(),
    }
    assert (
        client.get(endpoint, headers=volunteer_headers, params=params).status_code
        == 403
    )
    response = client.get(endpoint, headers=admin, params=params)
    assert response.status_code == 200, response.text
    services = response.json()
    assert len(services) == 3
    assert all(item["is_recurring"] for item in services)
    assert services[0]["starts_at"].startswith(today.isoformat())
    assert client.get(endpoint, headers=admin, params=params).json() == services

    today_id, future_id = services[0]["service_id"], services[1]["service_id"]
    assert (
        client.put(
            f"{_url(future_id)}/planned/{volunteer}",
            headers=admin,
            json={"role": "reception"},
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"{_url(today_id)}/actual/{volunteer}",
            headers=admin,
            json={"role": "reception"},
        ).status_code
        == 200
    )
    recurring_url = f"/api/admin/recurring-services/{schedule_id}"
    response = client.patch(recurring_url, headers=admin, json={"is_active": False})
    assert response.status_code == 200, response.text
    assert client.get(endpoint, headers=admin, params=params).json() == [services[0]]
    assert client.get(_url(future_id), headers=admin).status_code == 409
    assert client.get(_url(today_id), headers=admin).status_code == 200
    db.expire_all()
    saved = db.scalars(select(VolunteerAssignmentModel)).all()
    assert len(saved) == 1 and saved[0].service_id == UUID(future_id)
    response = client.patch(recurring_url, headers=admin, json={"is_active": True})
    assert response.status_code == 200, response.text
    assert client.get(endpoint, headers=admin, params=params).json() == services
    assert len(client.get(_url(future_id), headers=admin).json()["planned"]) == 1
