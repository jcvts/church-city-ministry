from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.models import (
    AttendanceModel,
    PagerAssignmentModel,
    PagerModel,
    ServiceModel,
    SessionClosureEventModel,
    SessionModel,
    UserModel,
)
from church_city_kids.infrastructure.persistence.session_closure_history import (
    SqlAlchemySessionClosureHistoryRepository,
)
from tests.api.test_main import api_client as api_client
from tests.api.test_main import (
    create_authenticated_headers,
    create_authorized_guardian,
    create_check_in_scenario,
)


def _scenario(
    db: Session,
    *,
    status: str = "open",
    offset: int = 0,
    cancelled: bool = False,
) -> tuple[UUID, UUID]:
    today = date.today()
    child_id, session_id = create_check_in_scenario(
        db,
        session_status=status,
        child_birth_date=date(today.year - 4, 1, 1),
    )
    room_session = db.get(SessionModel, session_id)
    assert room_session is not None
    service = db.get(ServiceModel, room_session.service_id)
    assert service is not None
    service.starts_at = datetime.combine(today + timedelta(days=offset), time(9))
    service.ends_at = service.starts_at + timedelta(hours=2)
    service.is_cancelled = cancelled
    db.commit()
    return child_id, session_id


@pytest.mark.parametrize("role", ["admin", "volunteer"])
def test_close_reopen_and_close_preserve_audit_and_attendance(
    api_client: tuple[TestClient, Session],
    role: str,
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role=role)
    actor = db.scalar(select(UserModel))
    assert actor is not None
    actor_id, actor_name = actor.id, actor.username
    child_id, session_id = _scenario(db)
    guardian_id = create_authorized_guardian(db, child_id)
    pager_id = uuid4()
    db.add(PagerModel(id=pager_id, code="1-01", is_active=True))
    db.commit()
    url = f"/api/sessions/{session_id}"

    assert client.post(f"{url}/close", headers=headers).status_code == 200
    history = client.get(f"{url}/closure-history", headers=headers).json()
    assert history["status"] == "closed"
    assert history["can_reopen"] is True
    assert [event["action"] for event in history["events"]] == ["closed"]
    closure_id = history["events"][0]["id"]

    # Normal opening is not a way to bypass the required justification.
    assert client.post(f"{url}/open", headers=headers).status_code == 409
    now = datetime.now(UTC)
    payload = {
        "child_id": str(child_id),
        "session_id": str(session_id),
        "occurred_at": now.isoformat(),
        "pager_id": str(pager_id),
    }
    rejected = client.post("/api/check-ins", headers=headers, json=payload)
    assert rejected.status_code == 409
    reopened = client.post(
        f"{url}/reopen",
        headers=headers,
        json={"reason": "  Encerrada por engano.  "},
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "open"
    assert (
        client.post(
            f"{url}/reopen", headers=headers, json={"reason": "Repetição"}
        ).status_code
        == 409
    )

    entered = client.post("/api/check-ins", headers=headers, json=payload)
    assert entered.status_code == 201, entered.text
    attendance_id = entered.json()["attendance_id"]
    # Failed closure must not create a closure event.
    assert client.post(f"{url}/close", headers=headers).status_code == 409
    checked_out = client.post(
        "/api/check-outs",
        headers=headers,
        json={
            "attendance_id": attendance_id,
            "guardian_id": str(guardian_id),
            "occurred_at": (now + timedelta(minutes=10)).isoformat(),
        },
    )
    assert checked_out.status_code == 200, checked_out.text
    db.expire_all()
    released = db.scalar(select(PagerAssignmentModel))
    assert released is not None and released.released_at is not None
    assignment_id, release_time = released.id, released.released_at
    assert client.post(f"{url}/close", headers=headers).status_code == 200
    # A second reopening is another event, not an overwrite.
    assert (
        client.post(
            f"{url}/reopen",
            headers=headers,
            json={"reason": "Receber mais crianças"},
        ).status_code
        == 200
    )
    history = client.get(f"{url}/closure-history", headers=headers).json()
    assert history["status"] == "open"
    assert history["can_reopen"] is False
    events = history["events"]
    assert [item["action"] for item in events] == [
        "closed",
        "reopened",
        "closed",
        "reopened",
    ]
    assert events[0]["id"] == closure_id
    assert events[1]["reason"] == "Encerrada por engano."
    assert events[3]["reason"] == "Receber mais crianças"
    assert all(item["user_id"] == str(actor_id) for item in events)
    assert all(item["username"] == actor_name for item in events)
    assert all(
        datetime.fromisoformat(item["occurred_at"]).utcoffset() == timedelta(0)
        for item in events
    )
    db.expire_all()
    attendance = db.get(AttendanceModel, UUID(attendance_id))
    assert attendance is not None
    assert attendance.checked_out_at is not None
    assert attendance.checked_out_by_guardian_id == guardian_id
    assignments = db.scalars(select(PagerAssignmentModel)).all()
    assert len(assignments) == 1
    assert assignments[0].id == assignment_id
    assert assignments[0].released_at == release_time


@pytest.mark.parametrize(
    ("session_status", "offset", "cancelled"),
    [
        ("scheduled", 0, False),
        ("open", 0, False),
        ("cancelled", 0, False),
        ("closed", -1, False),
        ("closed", 1, False),
        ("closed", 0, True),
    ],
)
def test_reopen_invalid_state_does_not_write_events(
    api_client: tuple[TestClient, Session],
    session_status: str,
    offset: int,
    cancelled: bool,
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="admin")
    _, session_id = _scenario(
        db,
        status=session_status,
        offset=offset,
        cancelled=cancelled,
    )
    url = f"/api/sessions/{session_id}"
    report = client.get(f"{url}/closure-history", headers=headers)
    assert report.status_code == 200
    assert report.json()["can_reopen"] is False
    assert (
        client.post(
            f"{url}/reopen", headers=headers, json={"reason": "Teste"}
        ).status_code
        == 409
    )
    db.expire_all()
    room_session = db.get(SessionModel, session_id)
    assert room_session is not None and room_session.status == session_status
    assert db.scalars(select(SessionClosureEventModel)).all() == []


def test_legacy_closure_and_required_reason(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    _, session_id = _scenario(db, status="closed")
    url = f"/api/sessions/{session_id}"
    assert client.get(f"{url}/closure-history").status_code == 401
    assert client.post(f"{url}/reopen", json={"reason": "Teste"}).status_code == 401
    assert (
        client.get(
            f"/api/sessions/{uuid4()}/closure-history", headers=headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/sessions/{uuid4()}/reopen",
            headers=headers,
            json={"reason": "Teste"},
        ).status_code
        == 404
    )
    for payload in ({}, {"reason": " \t "}, {"reason": "a" * 501}):
        response = client.post(f"{url}/reopen", headers=headers, json=payload)
        assert response.status_code == 422
    history = client.get(f"{url}/closure-history", headers=headers).json()
    assert history["events"] == []
    assert history["can_reopen"] is True
    response = client.post(
        f"{url}/reopen", headers=headers, json={"reason": "Fechamento anterior"}
    )
    assert response.status_code == 200
    history = client.get(f"{url}/closure-history", headers=headers).json()
    # Historical closures have no invented actor or timestamp.
    assert [item["action"] for item in history["events"]] == ["reopened"]


@pytest.mark.parametrize(
    ("action", "initial_status"),
    [
        ("close", "open"),
        ("reopen", "closed"),
    ],
)
def test_audit_failure_rolls_back_status(
    api_client: tuple[TestClient, Session],
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    initial_status: str,
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db)
    _, session_id = _scenario(db, status=initial_status)

    def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Simulated audit failure")

    monkeypatch.setattr(SqlAlchemySessionClosureHistoryRepository, "record", fail)
    response = client.post(
        f"/api/sessions/{session_id}/{action}",
        headers=headers,
        json={"reason": "Teste de rollback"},
    )
    assert response.status_code == 500
    db.expire_all()
    room_session = db.get(SessionModel, session_id)
    assert room_session is not None and room_session.status == initial_status
    assert db.scalars(select(SessionClosureEventModel)).all() == []
