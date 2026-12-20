from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.models import (
    AttendanceModel,
    ChildGuardianModel,
    ChildModel,
    FamilyModel,
    GuardianModel,
    PagerAssignmentModel,
    PagerModel,
    RecurringServiceScheduleModel,
    RoomModel,
    ServiceModel,
    SessionModel,
)
from tests.api.test_main import api_client as api_client
from tests.api.test_main import create_authenticated_headers


def _occurrence(
    db: Session,
    schedule_id: int | None,
    day: date,
    room_id: UUID,
    *,
    session_status: str = "scheduled",
    cancelled: bool = False,
) -> tuple[UUID, UUID]:
    service_id, session_id = uuid4(), uuid4()
    db.add(
        ServiceModel(
            id=service_id,
            name="Culto de teste",
            starts_at=datetime.combine(day, time(18)),
            ends_at=datetime.combine(day, time(20)),
            recurring_schedule_id=schedule_id,
            is_cancelled=cancelled,
        )
    )
    db.flush()
    db.add(
        SessionModel(
            id=session_id,
            service_id=service_id,
            room_id=room_id,
            name="Sala de teste",
            min_age_years=0,
            max_age_years=18,
            status=session_status,
        )
    )
    db.commit()
    return service_id, session_id


def _patch_status(
    client: TestClient,
    headers: dict[str, str],
    schedule_id: int,
    active: bool,
) -> None:
    response = client.patch(
        f"/api/admin/recurring-services/{schedule_id}",
        headers=headers,
        json={"is_active": active},
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_active"] is active


def _service_ids(
    client: TestClient, headers: dict[str, str], day: date | None = None
) -> set[str]:
    path = "/api/services" if day is None else f"/api/services?date={day}"
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    return {item["service_id"] for item in response.json()}


def test_disabled_recurrence_hides_unused_occurrences_and_restores_eligible_ones(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    volunteer = create_authenticated_headers(db, role="volunteer")
    today = date.today()
    room_id = uuid4()
    db.add(
        RoomModel(
            id=room_id,
            name="Recorrência teste",
            is_active=True,
            min_age_years=0,
            max_age_years=18,
        )
    )
    db.commit()
    response = client.post(
        "/api/admin/recurring-services",
        headers=admin,
        json={
            "name": "Culto diário",
            "frequency": "daily",
            "start_date": today.isoformat(),
            "starts_at": "18:00",
            "ends_at": "20:00",
        },
    )
    assert response.status_code == 201, response.text
    schedule_id = response.json()["id"]

    # A real call to the list endpoint materializes today's occurrence.
    visible = _service_ids(client, volunteer, today)
    db.expire_all()
    generated = db.scalar(
        select(ServiceModel).where(ServiceModel.recurring_schedule_id == schedule_id)
    )
    assert generated is not None
    service_id = generated.id
    assert str(service_id) in visible
    session = db.scalar(
        select(SessionModel).where(SessionModel.service_id == service_id)
    )
    assert session is not None
    session_id = session.id
    tomorrow = today + timedelta(days=1)
    future_id, _ = _occurrence(db, schedule_id, tomorrow, room_id)
    old_id, _ = _occurrence(
        db, schedule_id, today - timedelta(days=1), room_id, cancelled=True
    )
    manual_id, _ = _occurrence(db, None, today, room_id)

    response = client.patch(
        f"/api/admin/recurring-services/{schedule_id}",
        headers=volunteer,
        json={"is_active": False},
    )
    assert response.status_code == 403

    _patch_status(client, admin, schedule_id, False)
    # Test the exact original bug: another GET does not regenerate the service.
    assert str(service_id) not in _service_ids(client, volunteer, today)
    assert str(future_id) not in _service_ids(client, volunteer, tomorrow)
    visible = _service_ids(client, volunteer)
    assert not {str(service_id), str(future_id), str(old_id)} & visible
    assert str(manual_id) in visible

    for path in (
        f"/api/sessions?service_id={service_id}",
        f"/api/services/{service_id}/attendances",
        f"/api/services/{service_id}/pagers",
        f"/api/services/{service_id}/volunteers",
        f"/api/services/{service_id}/pending-attendances",
    ):
        response = client.get(path, headers=volunteer)
        assert response.status_code == 409, response.text
        assert response.json()["detail"] == "Service is cancelled"

    response = client.post(f"/api/sessions/{session_id}/open", headers=volunteer)
    assert response.status_code == 409
    response = client.post(
        "/api/check-ins",
        headers=volunteer,
        json={
            "child_id": str(uuid4()),
            "session_id": str(session_id),
            "occurred_at": datetime.now(UTC).isoformat(),
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "Service is cancelled"

    db.expire_all()
    cancelled = db.get(ServiceModel, service_id)
    assert cancelled is not None and cancelled.is_cancelled
    existing_session = db.get(SessionModel, session_id)
    assert existing_session is not None
    assert existing_session.status.lower() == "scheduled"

    _patch_status(client, admin, schedule_id, True)
    assert str(service_id) in _service_ids(client, volunteer, today)
    assert str(future_id) in _service_ids(client, volunteer, tomorrow)
    assert str(old_id) not in _service_ids(client, volunteer)
    assert (
        client.get(
            f"/api/sessions?service_id={service_id}", headers=volunteer
        ).status_code
        == 200
    )
    # Reactivation retains the original service and sessions rather than
    # generating duplicates.
    db.expire_all()
    ids = db.scalars(
        select(ServiceModel.id).where(
            ServiceModel.recurring_schedule_id == schedule_id,
            ServiceModel.starts_at >= datetime.combine(today, time.min),
            ServiceModel.starts_at < datetime.combine(tomorrow, time.min),
        )
    ).all()
    assert ids == [service_id]
    assert db.get(SessionModel, session_id) is not None
    response = client.post(f"/api/sessions/{session_id}/open", headers=volunteer)
    assert response.status_code == 200, response.text


def test_disabling_recurrence_preserves_open_sessions_checkout_and_history(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    today = date.today()
    room_id, family_id, child_id, guardian_id, pager_id = (uuid4() for _ in range(5))
    schedule = RecurringServiceScheduleModel(
        name="Culto com presença",
        frequency="weekly",
        start_date=today,
        weekday=today.weekday(),
        starts_at=time(18),
        ends_at=time(20),
        is_active=True,
    )
    db.add_all(
        [
            schedule,
            RoomModel(
                id=room_id,
                name="Sala em andamento",
                is_active=True,
                min_age_years=0,
                max_age_years=18,
            ),
            FamilyModel(id=family_id, is_active=True),
            PagerModel(id=pager_id, code="REC-01", is_active=True),
        ]
    )
    db.flush()
    schedule_id = schedule.id
    db.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Criança de teste",
                birth_date=today - timedelta(days=5 * 365),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="Responsável de teste",
                phone=None,
                is_active=True,
            ),
        ]
    )
    db.flush()
    db.add(
        ChildGuardianModel(
            id=uuid4(),
            child_id=child_id,
            guardian_id=guardian_id,
            authorized_pickup=True,
        )
    )
    db.commit()
    service_id, session_id = _occurrence(
        db, schedule_id, today, room_id, session_status="open"
    )
    closed_id, _ = _occurrence(
        db, schedule_id, today - timedelta(days=7), room_id, session_status="closed"
    )
    attendance_id, assignment_id = uuid4(), uuid4()
    checked_in_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=15)
    db.add_all(
        [
            AttendanceModel(
                id=attendance_id,
                child_id=child_id,
                session_id=session_id,
                checked_in_at=checked_in_at,
            ),
            PagerAssignmentModel(
                id=assignment_id,
                pager_id=pager_id,
                family_id=family_id,
                service_id=service_id,
                assigned_at=checked_in_at,
            ),
        ]
    )
    db.commit()

    _patch_status(client, admin, schedule_id, False)
    assert {str(service_id), str(closed_id)} <= _service_ids(client, admin)
    response = client.get(f"/api/services/{service_id}/attendances", headers=admin)
    assert response.status_code == 200, response.text
    assert {item["attendance_id"] for item in response.json()} == {str(attendance_id)}
    assert (
        client.post(f"/api/sessions/{session_id}/close", headers=admin).status_code
        == 409
    )

    response = client.post(
        "/api/check-outs",
        headers=admin,
        json={
            "attendance_id": str(attendance_id),
            "guardian_id": str(guardian_id),
            "occurred_at": datetime.now(UTC).isoformat(),
        },
    )
    assert response.status_code == 200, response.text
    assert (
        client.post(f"/api/sessions/{session_id}/close", headers=admin).status_code
        == 200
    )

    db.expire_all()
    attendance = db.get(AttendanceModel, attendance_id)
    assert attendance is not None
    assert attendance.checked_out_by_guardian_id == guardian_id
    pager_assignment = db.get(PagerAssignmentModel, assignment_id)
    assert pager_assignment is not None and pager_assignment.released_at is not None
    assert str(service_id) in _service_ids(client, admin, today)
    db.expire_all()
    service = db.get(ServiceModel, service_id)
    assert service is not None and not service.is_cancelled
