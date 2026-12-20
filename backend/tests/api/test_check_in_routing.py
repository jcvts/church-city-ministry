from datetime import date, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.domain.attendance import Attendance
from church_city_kids.infrastructure.persistence.models import (
    AttendanceModel,
    MinistrySettingsModel,
    PagerAssignmentModel,
    PagerModel,
    RoomModel,
    ServiceModel,
    SessionModel,
)
from church_city_kids.infrastructure.persistence.repositories import (
    SqlAlchemyCheckInRepository,
)
from tests.api.test_main import api_client as api_client
from tests.api.test_main import (
    create_authenticated_headers,
    create_check_in_scenario,
    create_pager_check_in_sibling,
    make_pager_check_in_payload,
)


def add_destination(
    db: Session,
    service_id: UUID,
    *,
    status: str = "scheduled",
    active: bool = True,
    min_age: int = 6,
    max_age: int = 11,
) -> UUID:
    room_id, session_id = uuid4(), uuid4()
    name = f"Kids {room_id}"
    db.add(RoomModel(id=room_id, name=name, is_active=active))
    db.flush()
    db.add(
        SessionModel(
            id=session_id,
            service_id=service_id,
            room_id=room_id,
            name=name,
            min_age_years=min_age,
            max_age_years=max_age,
            status=status,
        )
    )
    db.commit()
    return session_id


def payload(
    child_id: UUID,
    source_id: UUID,
    *,
    destination_id: UUID | None = None,
    pager_id: UUID | None = None,
) -> dict[str, object]:
    return {
        **make_pager_check_in_payload(child_id, source_id, pager_id),
        "suggest_room_redirect": True,
        "redirect_session_id": str(destination_id) if destination_id else None,
    }


def session_status(db: Session, session_id: UUID) -> str:
    db.expire_all()
    session = db.get(SessionModel, session_id)
    assert session is not None
    return session.status


@pytest.mark.parametrize("destination_status", ["open", "scheduled"])
def test_room_redirect_requires_confirmation_and_uses_correct_room(
    api_client: tuple[TestClient, Session],
    destination_status: str,
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    child_id, source_id = create_check_in_scenario(
        db, child_birth_date=date(2018, 10, 18)
    )
    source = db.get(SessionModel, source_id)
    assert source is not None
    destination_id = add_destination(db, source.service_id, status=destination_status)
    body = payload(child_id, source_id)
    assert client.post("/api/check-ins", json=body).status_code == 401
    legacy = client.post(
        "/api/check-ins",
        headers=headers,
        json=make_pager_check_in_payload(child_id, source_id, None),
    )
    assert legacy.status_code == 422
    assert legacy.json()["detail"] == "Child age is out of range"

    preview = client.post("/api/check-ins", headers=headers, json=body)
    assert preview.status_code == 422, preview.text
    options = preview.json()["detail"]
    assert options["code"] == "room_redirect_required"
    assert options["age"] == 7  # Birthday is the day after this service.
    assert [item["session_id"] for item in options["destinations"]] == [
        str(destination_id)
    ]
    assert options["destinations"][0]["status"] == destination_status
    assert session_status(db, destination_id) == destination_status
    assert db.scalars(select(AttendanceModel)).all() == []
    assert db.scalars(select(PagerAssignmentModel)).all() == []

    confirmed = client.post(
        "/api/check-ins",
        headers=headers,
        json=payload(child_id, source_id, destination_id=destination_id),
    )
    assert confirmed.status_code == 201, confirmed.text
    assert session_status(db, destination_id) == "open"
    assert session_status(db, source_id) == "open"
    attendance = db.scalars(select(AttendanceModel)).one()
    assert attendance.session_id == destination_id
    assert attendance.child_id == child_id
    assert confirmed.json() == {"attendance_id": str(attendance.id)}


def test_room_redirect_offers_only_current_eligible_sessions(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    child_id, source_id = create_check_in_scenario(
        db, child_birth_date=date(2018, 5, 10)
    )
    source = db.get(SessionModel, source_id)
    assert source is not None
    service_id = source.service_id
    first = add_destination(db, service_id)
    second = add_destination(db, service_id, status="open")
    closed = add_destination(db, service_id, status="closed")
    cancelled = add_destination(db, service_id, status="cancelled")
    inactive = add_destination(db, service_id, active=False)
    wrong_age = add_destination(db, service_id, min_age=0, max_age=2)
    other_service_id = uuid4()
    db.add(
        ServiceModel(
            id=other_service_id,
            name="Other service",
            starts_at=datetime(2026, 10, 17, 19),
        )
    )
    db.commit()
    other = add_destination(db, other_service_id)
    preview = client.post(
        "/api/check-ins", headers=headers, json=payload(child_id, source_id)
    )
    assert preview.status_code == 422
    assert {
        item["session_id"] for item in preview.json()["detail"]["destinations"]
    } == {str(first), str(second)}
    for invalid in (closed, cancelled, inactive, wrong_age, other, source_id):
        response = client.post(
            "/api/check-ins",
            headers=headers,
            json=payload(child_id, source_id, destination_id=invalid),
        )
        assert response.status_code == 422, response.text
        assert response.json()["detail"]["code"] == "room_redirect_required"
    assert session_status(db, first) == "scheduled"
    assert session_status(db, closed) == "closed"
    assert session_status(db, other) == "scheduled"
    assert db.scalars(select(AttendanceModel)).all() == []

    # A room opened and closed after the initial list was displayed.
    target = db.get(SessionModel, first)
    assert target is not None
    target.status = "closed"
    db.commit()
    stale = client.post(
        "/api/check-ins",
        headers=headers,
        json=payload(child_id, source_id, destination_id=first),
    )
    assert stale.status_code == 422
    assert [item["session_id"] for item in stale.json()["detail"]["destinations"]] == [
        str(second)
    ]
    assert session_status(db, first) == "closed"

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json=payload(child_id, source_id, destination_id=second),
    )
    assert response.status_code == 201
    db.expire_all()
    assert db.scalars(select(AttendanceModel)).one().session_id == second


def test_room_redirect_has_no_destination_or_cannot_override_correct_age(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    child_id, source_id = create_check_in_scenario(
        db, child_birth_date=date(2018, 5, 10)
    )
    response = client.post(
        "/api/check-ins", headers=headers, json=payload(child_id, source_id)
    )
    assert response.status_code == 422
    assert response.json()["detail"]["destinations"] == []
    assert db.scalars(select(AttendanceModel)).all() == []

    # The original room is now suitable; a stale redirect cannot move the child.
    source = db.get(SessionModel, source_id)
    assert source is not None
    source.max_age_years = 11
    db.commit()
    destination_id = add_destination(db, source.service_id)
    response = client.post(
        "/api/check-ins",
        headers=headers,
        json=payload(child_id, source_id, destination_id=destination_id),
    )
    assert response.status_code == 409
    assert session_status(db, destination_id) == "scheduled"
    assert db.scalars(select(AttendanceModel)).all() == []


@pytest.mark.parametrize("failure", ["required_pager", "unknown_pager", "late_failure"])
def test_room_redirect_rolls_back_session_opening_on_failed_checkin(
    api_client: tuple[TestClient, Session],
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    child_id, source_id = create_check_in_scenario(
        db, child_birth_date=date(2018, 5, 10)
    )
    source = db.get(SessionModel, source_id)
    assert source is not None
    destination_id = add_destination(db, source.service_id)
    db.add(MinistrySettingsModel(id=1, pager_required=True))
    pager_id = None
    expected = 409
    if failure == "unknown_pager":
        pager_id = uuid4()
        expected = 404
    elif failure == "late_failure":
        pager_id = uuid4()
        db.add(PagerModel(id=pager_id, code="003", is_active=True))
        original = SqlAlchemyCheckInRepository.add_attendance

        def fail_after_insert(
            repository: SqlAlchemyCheckInRepository, attendance: Attendance
        ) -> None:
            original(repository, attendance)
            raise RuntimeError("Simulated database failure")

        monkeypatch.setattr(
            SqlAlchemyCheckInRepository, "add_attendance", fail_after_insert
        )
        expected = 500
    db.commit()
    response = client.post(
        "/api/check-ins",
        headers=headers,
        json=payload(
            child_id, source_id, destination_id=destination_id, pager_id=pager_id
        ),
    )
    assert response.status_code == expected, response.text
    assert session_status(db, destination_id) == "scheduled"
    assert session_status(db, source_id) == "open"
    assert db.scalars(select(AttendanceModel)).all() == []
    assert db.scalars(select(PagerAssignmentModel)).all() == []


def test_room_redirect_reuses_family_pager_and_rejects_duplicate(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    child_id, source_id = create_check_in_scenario(db)
    sibling_id, destination_id = create_pager_check_in_sibling(db, child_id, source_id)
    destination = db.get(SessionModel, destination_id)
    assert destination is not None
    destination.status = "scheduled"
    pager_id = uuid4()
    db.add(PagerModel(id=pager_id, code="001", is_active=True))
    db.add(MinistrySettingsModel(id=1, pager_required=True))
    db.commit()

    first = client.post(
        "/api/check-ins",
        headers=headers,
        json=make_pager_check_in_payload(child_id, source_id, pager_id),
    )
    assert first.status_code == 201, first.text
    confirmed = payload(sibling_id, source_id, destination_id=destination_id)
    second = client.post("/api/check-ins", headers=headers, json=confirmed)
    assert second.status_code == 201, second.text
    duplicate = client.post("/api/check-ins", headers=headers, json=confirmed)
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["detail"] == "Child already checked in"
    assert session_status(db, destination_id) == "open"
    assignments = db.scalars(select(PagerAssignmentModel)).all()
    assert len(assignments) == 1
    assert assignments[0].pager_id == pager_id
    assert {item.session_id for item in db.scalars(select(AttendanceModel)).all()} == {
        source_id,
        destination_id,
    }


def test_room_redirect_preserves_previous_attendance_regularization(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    child_id, source_id = create_check_in_scenario(
        db, child_birth_date=date(2018, 5, 10)
    )
    source = db.get(SessionModel, source_id)
    assert source is not None
    destination_id = add_destination(db, source.service_id)
    old_service_id = uuid4()
    db.add(
        ServiceModel(
            id=old_service_id,
            name="Previous service",
            starts_at=datetime(2020, 10, 10, 9),
            ends_at=datetime(2020, 10, 10, 12),
        )
    )
    db.commit()
    old_session_id = add_destination(
        db, old_service_id, status="open", min_age=0, max_age=5
    )
    previous_id = uuid4()
    db.add(
        AttendanceModel(
            id=previous_id,
            child_id=child_id,
            session_id=old_session_id,
            checked_in_at=datetime(2020, 10, 10, 10),
        )
    )
    db.commit()

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json=payload(child_id, source_id, destination_id=destination_id),
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == {
        "code": "pending_attendance",
        "attendance_ids": [str(previous_id)],
    }
    assert session_status(db, destination_id) == "scheduled"
    assert db.scalars(select(AttendanceModel)).one().id == previous_id
    assert db.scalars(select(PagerAssignmentModel)).all() == []
