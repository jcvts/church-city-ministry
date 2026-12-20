from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from church_city_kids.api.dependencies import (
    get_db_session,
    get_jwt_token_service,
)
from church_city_kids.api.main import app
from church_city_kids.domain.people import Family, Guardian
from church_city_kids.infrastructure.persistence.database import (
    create_sqlite_engine,
)
from church_city_kids.infrastructure.persistence.models import (
    AttendanceModel,
    Base,
    ChildGuardianModel,
    ChildModel,
    FamilyModel,
    GuardianModel,
    MinistrySettingsModel,
    PagerAssignmentModel,
    PagerModel,
    RecurringServiceScheduleModel,
    RoomModel,
    ServiceModel,
    SessionModel,
    UserModel,
    VolunteerAssignmentModel,
    VolunteerModel,
)
from church_city_kids.infrastructure.persistence.repositories import (
    FamilyRepository,
    GuardianRepository,
)
from church_city_kids.infrastructure.security.jwt_tokens import (
    JwtTokenService,
)
from church_city_kids.infrastructure.security.passwords import (
    PasswordHasher,
)


def create_authenticated_headers(
    session: Session,
    *,
    role: str = "volunteer",
) -> dict[str, str]:
    user_id = uuid4()

    session.add(
        UserModel(
            id=user_id,
            username=f"test-user-{user_id}",
            password_hash="test-hash",
            is_active=True,
            role=role,
        )
    )
    session.commit()

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )

    token = token_service.create_access_token(user_id)

    return {"Authorization": f"Bearer {token}"}


def create_check_in_scenario(
    session: Session,
    *,
    child_is_active: bool = True,
    family_is_active: bool = True,
    session_status: str = "open",
    child_birth_date: date = date(2021, 5, 10),
) -> tuple[UUID, UUID]:
    family_id = uuid4()
    child_id = uuid4()
    service_id = uuid4()
    room_id = uuid4()
    session_id = uuid4()

    session.add_all(
        [
            FamilyModel(id=family_id, is_active=family_is_active),
            ServiceModel(
                id=service_id,
                name="Sunday Service",
                starts_at=datetime(2026, 10, 17, 9, 0),
                ends_at=datetime(2026, 10, 17, 12, 0),
            ),
            RoomModel(
                id=room_id,
                name="Sala Infantil",
                normalized_name="sala infantil",
                is_active=True,
            ),
        ]
    )
    session.flush()

    session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Maria Silva",
                birth_date=child_birth_date,
                is_active=child_is_active,
            ),
            SessionModel(
                id=session_id,
                service_id=service_id,
                room_id=room_id,
                name="Infantil",
                min_age_years=3,
                max_age_years=5,
                status=session_status,
            ),
        ]
    )
    session.commit()

    return child_id, session_id


def create_authorized_guardian(
    session: Session,
    child_id: UUID,
) -> UUID:
    child = session.get(ChildModel, child_id)
    assert child is not None

    guardian_id = uuid4()

    session.add(
        GuardianModel(
            id=guardian_id,
            family_id=child.family_id,
            full_name="João Silva",
            is_active=True,
        )
    )
    session.flush()

    session.add(
        ChildGuardianModel(
            id=uuid4(),
            child_id=child_id,
            guardian_id=guardian_id,
            relationship="father",
            authorized_pickup=True,
        )
    )
    session.commit()

    return guardian_id


def create_pager_test_service(session: Session) -> UUID:
    service_id = uuid4()

    session.add(
        ServiceModel(
            id=service_id,
            name="Sunday Service",
            starts_at=datetime(2026, 10, 17, 9, 0),
            ends_at=datetime(2026, 10, 17, 12, 0),
        )
    )
    session.commit()

    return service_id


@pytest.fixture
def api_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, Session], None, None]:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    monkeypatch.setattr(
        "church_city_kids.api.main.engine",
        engine,
    )
    monkeypatch.setenv(
        "CHURCH_CITY_JWT_SECRET_KEY",
        "test-only-jwt-secret-key-at-least-32-bytes",
    )

    backup_manager = Mock()
    app.state.backup_manager = backup_manager

    def override_get_db_session() -> Generator[Session, None, None]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db_session] = override_get_db_session

    app.dependency_overrides[get_jwt_token_service] = lambda: JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )

    try:
        with TestClient(
            app,
            raise_server_exceptions=False,
        ) as client:
            with Session(engine) as verification_session:
                yield client, verification_session
    finally:
        app.dependency_overrides.clear()
        del app.state.backup_manager
        engine.dispose()


def test_health_check(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get("/health")

    assert response.status_code == 200


def test_register_child(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    verification_session.add(
        MinistrySettingsModel(
            pager_required=True,
        )
    )
    verification_session.commit()
    headers = create_authenticated_headers(verification_session)

    response = client.post(
        "/api/children",
        headers=headers,
        json={
            "child_name": "Maria Silva",
            "birth_date": "2021-05-10",
            "guardian_name": "Ana Silva",
            "guardian_phone": "82999999999",
            "relationship": "Mother",
        },
    )

    assert response.status_code == 201

    body = response.json()

    assert "family_id" in body
    assert "child_id" in body
    assert "guardian_id" in body

    child_id = UUID(body["child_id"])
    family_id = UUID(body["family_id"])
    guardian_id = UUID(body["guardian_id"])

    child = verification_session.get(ChildModel, child_id)
    family = verification_session.get(FamilyModel, family_id)
    guardian = verification_session.get(GuardianModel, guardian_id)

    assert child is not None
    assert child.full_name == "Maria Silva"
    assert child.birth_date == date(2021, 5, 10)

    assert family is not None

    assert guardian is not None
    assert guardian.full_name == "Ana Silva"
    assert guardian.phone == "+5582999999999"


def test_list_children_returns_matching_children(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    matching_child_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=matching_child_id,
                family_id=family_id,
                full_name="Maria Silva",
                birth_date=date(2021, 5, 10),
                is_active=True,
            ),
            ChildModel(
                id=uuid4(),
                family_id=family_id,
                full_name="João Silva",
                birth_date=date(2020, 3, 15),
                is_active=True,
            ),
        ]
    )
    verification_session.commit()

    response = client.get(
        "/api/children",
        params={"name": "maria"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(matching_child_id),
            "family_id": str(family_id),
            "full_name": "Maria Silva",
            "birth_date": "2021-05-10",
        }
    ]


def test_list_children_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get(
        "/api/children",
        params={"name": "maria"},
    )

    assert response.status_code == 401


def test_list_children_returns_empty_list_when_no_matches(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.get(
        "/api/children",
        params={"name": "NomeInexistente"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_create_service_creates_sessions_for_active_rooms(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    nursery_id = uuid4()
    children_id = uuid4()
    inactive_id = uuid4()

    verification_session.add_all(
        [
            RoomModel(
                id=nursery_id,
                name="Sala 1",
                normalized_name="sala 1",
                is_active=True,
                min_age_years=3,
                max_age_years=5,
            ),
            RoomModel(
                id=children_id,
                name="Sala 2",
                normalized_name="sala 2",
                is_active=True,
                min_age_years=6,
                max_age_years=11,
            ),
            RoomModel(
                id=inactive_id,
                name="Sala desativada",
                normalized_name="sala desativada",
                is_active=False,
                min_age_years=12,
                max_age_years=14,
            ),
        ]
    )
    verification_session.commit()

    response = client.post(
        "/api/services",
        headers=headers,
        json={
            "name": "Culto 22/11/2026",
            "starts_at": "2026-11-22T09:00:00",
            "ends_at": "2026-11-22T11:00:00",
        },
    )

    assert response.status_code == 201

    service_id = UUID(response.json()["service_id"])
    service = verification_session.get(ServiceModel, service_id)

    assert service is not None
    assert service.name == "Culto 22/11/2026"

    sessions = verification_session.scalars(
        select(SessionModel)
        .where(SessionModel.service_id == service_id)
        .order_by(SessionModel.name)
    ).all()

    assert len(sessions) == 2

    sessions_by_room = {session.room_id: session for session in sessions}

    nursery_session = sessions_by_room[nursery_id]
    assert nursery_session.name == "Sala 1"
    assert nursery_session.min_age_years == 3
    assert nursery_session.max_age_years == 5

    children_session = sessions_by_room[children_id]
    assert children_session.name == "Sala 2"
    assert children_session.min_age_years == 6
    assert children_session.max_age_years == 11

    assert inactive_id not in sessions_by_room


def test_create_room(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.post(
        "/api/rooms",
        headers=headers,
        json={"name": "Sala Infantil"},
    )

    assert response.status_code == 201

    room_id = UUID(response.json()["room_id"])
    room = verification_session.get(RoomModel, room_id)

    assert room is not None
    assert room.name == "Sala Infantil"
    assert room.is_active is True


def test_list_rooms_returns_only_active_rooms(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    active_room_id = uuid4()
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    verification_session.add_all(
        [
            RoomModel(
                id=active_room_id,
                name="Sala Infantil",
                normalized_name="sala infantil",
                is_active=True,
                min_age_years=3,
                max_age_years=5,
            ),
            RoomModel(
                id=uuid4(),
                name="Sala Desativada",
                normalized_name="sala desativada",
                is_active=False,
            ),
        ]
    )
    verification_session.commit()

    response = client.get(
        "/api/rooms",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json() == [
        {
            "id": str(active_room_id),
            "name": "Sala Infantil",
            "min_age_years": 3,
            "max_age_years": 5,
        }
    ]


def test_create_session(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    service_id = uuid4()
    room_id = uuid4()

    verification_session.add_all(
        [
            ServiceModel(
                id=service_id,
                name="Sunday Service",
                starts_at=datetime(2026, 10, 11, 19, 0),
                ends_at=None,
            ),
            RoomModel(
                id=room_id,
                name="Sala Infantil",
                is_active=True,
            ),
        ]
    )
    verification_session.commit()

    response = client.post(
        "/api/sessions",
        headers=headers,
        json={
            "service_id": str(service_id),
            "room_id": str(room_id),
            "name": "Infantil",
            "min_age_years": 3,
            "max_age_years": 5,
        },
    )

    assert response.status_code == 201

    session_id = UUID(response.json()["session_id"])

    created_session = verification_session.get(
        SessionModel,
        session_id,
    )

    assert created_session is not None
    assert created_session.service_id == service_id
    assert created_session.room_id == room_id
    assert created_session.name == "Infantil"
    assert created_session.min_age_years == 3
    assert created_session.max_age_years == 5
    assert created_session.status == "scheduled"


def test_create_session_returns_404_when_service_not_found(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.post(
        "/api/sessions",
        headers=headers,
        json={
            "service_id": str(uuid4()),
            "room_id": str(uuid4()),
            "name": "Infantil",
            "min_age_years": 3,
            "max_age_years": 5,
        },
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Service not found",
    }

    assert verification_session.query(SessionModel).count() == 0


def test_create_session_returns_404_when_room_not_found(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )
    service_id = uuid4()

    verification_session.add(
        ServiceModel(
            id=service_id,
            name="Sunday Service",
            starts_at=datetime(2026, 10, 11, 19, 0),
            ends_at=None,
        )
    )
    verification_session.commit()

    response = client.post(
        "/api/sessions",
        headers=headers,
        json={
            "service_id": str(service_id),
            "room_id": str(uuid4()),
            "name": "Infantil",
            "min_age_years": 3,
            "max_age_years": 5,
        },
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Room not found",
    }

    assert verification_session.query(SessionModel).count() == 0


def test_create_session_returns_409_when_room_is_inactive(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )
    service_id = uuid4()
    room_id = uuid4()

    verification_session.add_all(
        [
            ServiceModel(
                id=service_id,
                name="Sunday Service",
                starts_at=datetime(2026, 10, 11, 19, 0),
                ends_at=None,
            ),
            RoomModel(
                id=room_id,
                name="Sala Infantil",
                is_active=False,
            ),
        ]
    )
    verification_session.commit()

    response = client.post(
        "/api/sessions",
        headers=headers,
        json={
            "service_id": str(service_id),
            "room_id": str(room_id),
            "name": "Infantil",
            "min_age_years": 3,
            "max_age_years": 5,
        },
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Room is inactive",
    }

    assert verification_session.query(SessionModel).count() == 0


def test_create_session_returns_409_when_room_already_assigned(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )
    service_id = uuid4()
    room_id = uuid4()

    verification_session.add_all(
        [
            ServiceModel(
                id=service_id,
                name="Sunday Service",
                starts_at=datetime(2026, 10, 11, 19, 0),
                ends_at=None,
            ),
            RoomModel(
                id=room_id,
                name="Sala Infantil",
                is_active=True,
            ),
        ]
    )
    verification_session.commit()

    payload = {
        "service_id": str(service_id),
        "room_id": str(room_id),
        "name": "Infantil",
        "min_age_years": 3,
        "max_age_years": 5,
    }

    first_response = client.post(
        "/api/sessions",
        headers=headers,
        json=payload,
    )

    assert first_response.status_code == 201

    duplicate_response = client.post(
        "/api/sessions",
        headers=headers,
        json={
            **payload,
            "name": "Outra Turma",
            "min_age_years": 6,
            "max_age_years": 11,
        },
    )

    assert duplicate_response.status_code == 409
    assert duplicate_response.json() == {
        "detail": "Room already assigned to this service",
    }

    persisted_sessions = (
        verification_session.query(SessionModel)
        .filter(SessionModel.service_id == service_id)
        .all()
    )

    assert len(persisted_sessions) == 1
    assert persisted_sessions[0].room_id == room_id
    assert persisted_sessions[0].name == "Infantil"


def test_create_session_returns_422_for_invalid_age_range(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    service_id = uuid4()
    room_id = uuid4()

    verification_session.add_all(
        [
            ServiceModel(
                id=service_id,
                name="Sunday Service",
                starts_at=datetime(2026, 10, 11, 19, 0),
                ends_at=None,
            ),
            RoomModel(
                id=room_id,
                name="Sala Infantil",
                is_active=True,
            ),
        ]
    )
    verification_session.commit()

    response = client.post(
        "/api/sessions",
        headers=headers,
        json={
            "service_id": str(service_id),
            "room_id": str(room_id),
            "name": "Infantil",
            "min_age_years": 11,
            "max_age_years": 3,
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Invalid age range",
    }

    assert verification_session.query(SessionModel).count() == 0


def test_create_room_returns_409_for_duplicate_name(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    first_response = client.post(
        "/api/rooms",
        headers=headers,
        json={"name": "Sala Infantil"},
    )

    assert first_response.status_code == 201

    duplicate_response = client.post(
        "/api/rooms",
        headers=headers,
        json={"name": "  sala   infantil  "},
    )

    assert duplicate_response.status_code == 409

    rooms = verification_session.query(RoomModel).all()

    assert len(rooms) == 1
    assert rooms[0].name == "Sala Infantil"


def test_check_in_child_creates_attendance(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )
    occurred_at = datetime(2026, 10, 17, 10, 0)

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": occurred_at.isoformat(),
        },
    )

    assert response.status_code == 201

    attendance_id = UUID(response.json()["attendance_id"])

    attendance = verification_session.get(
        AttendanceModel,
        attendance_id,
    )

    assert attendance is not None
    assert attendance.child_id == child_id
    assert attendance.session_id == session_id
    assert attendance.checked_in_at == occurred_at
    assert attendance.checked_out_at is None


def test_check_in_child_returns_404_when_child_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(uuid4()),
            "session_id": str(uuid4()),
            "occurred_at": "2026-10-17T10:00:00",
        },
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Child not found",
    }

    assert verification_session.query(AttendanceModel).count() == 0


def test_check_in_child_returns_404_when_session_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    family_id = uuid4()
    child_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        ChildModel(
            id=child_id,
            family_id=family_id,
            full_name="Maria Silva",
            birth_date=date(2021, 5, 10),
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(uuid4()),
            "occurred_at": "2026-10-17T10:00:00",
        },
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Session not found",
    }

    assert verification_session.query(AttendanceModel).count() == 0


def test_check_in_child_returns_409_when_already_checked_in(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    payload = {
        "child_id": str(child_id),
        "session_id": str(session_id),
        "occurred_at": "2026-10-17T10:00:00",
    }

    first_response = client.post(
        "/api/check-ins",
        json=payload,
        headers=headers,
    )

    assert first_response.status_code == 201

    second_response = client.post(
        "/api/check-ins",
        json=payload,
        headers=headers,
    )

    assert second_response.status_code == 409
    assert second_response.json() == {
        "detail": "Child already checked in",
    }

    assert verification_session.query(AttendanceModel).count() == 1


def test_check_in_child_returns_409_when_session_is_closed(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
        session_status="closed",
    )
    occurred_at = datetime(2026, 10, 17, 10, 0)

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": occurred_at.isoformat(),
        },
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Session is not open",
    }
    assert verification_session.query(AttendanceModel).count() == 0


def test_check_in_child_returns_409_when_child_is_inactive(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
        child_is_active=False,
    )
    occurred_at = datetime(2026, 10, 17, 10, 0)

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": occurred_at.isoformat(),
        },
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Child is inactive",
    }
    assert verification_session.query(AttendanceModel).count() == 0


def test_check_in_child_returns_409_when_family_is_inactive(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
        family_is_active=False,
    )
    occurred_at = datetime(2026, 10, 17, 10, 0)

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": occurred_at.isoformat(),
        },
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Family is inactive",
    }
    assert verification_session.query(AttendanceModel).count() == 0


def test_check_in_child_returns_422_when_child_age_is_out_of_range(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
        child_birth_date=date(2015, 5, 10),
    )
    occurred_at = datetime(2026, 10, 17, 10, 0)

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": occurred_at.isoformat(),
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Child age is out of range",
    }
    assert verification_session.query(AttendanceModel).count() == 0


def test_check_out_child_updates_attendance(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    guardian_id = create_authorized_guardian(
        verification_session,
        child_id,
    )

    check_in_response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": "2026-10-17T10:00:00",
        },
    )

    assert check_in_response.status_code == 201

    attendance_id = UUID(check_in_response.json()["attendance_id"])

    response = client.post(
        "/api/check-outs",
        headers=headers,
        json={
            "attendance_id": str(attendance_id),
            "guardian_id": str(guardian_id),
            "occurred_at": "2026-10-17T11:00:00",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "attendance_id": str(attendance_id),
    }

    verification_session.expire_all()

    attendance = verification_session.get(
        AttendanceModel,
        attendance_id,
    )

    assert attendance is not None
    assert attendance.checked_in_at == datetime(2026, 10, 17, 10, 0)
    assert attendance.checked_out_at == datetime(2026, 10, 17, 11, 0)
    assert attendance.checked_out_by_guardian_id == guardian_id


def test_check_out_child_returns_403_for_unauthorized_guardian(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    check_in_response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": "2026-10-17T10:00:00",
        },
    )

    assert check_in_response.status_code == 201
    attendance_id = UUID(check_in_response.json()["attendance_id"])

    # This guardian has no authorization to pick up the child.
    response = client.post(
        "/api/check-outs",
        headers=headers,
        json={
            "attendance_id": str(attendance_id),
            "guardian_id": str(uuid4()),
            "occurred_at": "2026-10-17T11:00:00",
        },
    )

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Guardian is not authorized to pick up this child",
    }

    verification_session.expire_all()

    attendance = verification_session.get(
        AttendanceModel,
        attendance_id,
    )

    assert attendance is not None
    assert attendance.checked_out_at is None
    assert attendance.checked_out_by_guardian_id is None


def test_check_out_child_returns_404_when_attendance_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    response = client.post(
        "/api/check-outs",
        headers=headers,
        json={
            "attendance_id": str(uuid4()),
            "guardian_id": str(uuid4()),
            "occurred_at": "2026-10-17T11:00:00",
        },
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Attendance not found",
    }

    assert verification_session.query(AttendanceModel).count() == 0


def test_check_out_child_returns_409_when_already_checked_out(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    guardian_id = create_authorized_guardian(
        verification_session,
        child_id,
    )

    check_in_response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": "2026-10-17T10:00:00",
        },
    )

    assert check_in_response.status_code == 201
    attendance_id = UUID(check_in_response.json()["attendance_id"])

    first_response = client.post(
        "/api/check-outs",
        headers=headers,
        json={
            "attendance_id": str(attendance_id),
            "occurred_at": "2026-10-17T11:00:00",
            "guardian_id": str(guardian_id),
        },
    )

    assert first_response.status_code == 200

    second_response = client.post(
        "/api/check-outs",
        headers=headers,
        json={
            "attendance_id": str(attendance_id),
            "occurred_at": "2026-10-17T11:30:00",
            "guardian_id": str(guardian_id),
        },
    )

    assert second_response.status_code == 409
    assert second_response.json() == {
        "detail": "Attendance already checked out",
    }

    verification_session.expire_all()

    attendance = verification_session.get(
        AttendanceModel,
        attendance_id,
    )

    assert attendance is not None
    assert attendance.checked_out_at == datetime(2026, 10, 17, 11, 0)
    assert verification_session.query(AttendanceModel).count() == 1


def test_check_out_child_returns_422_when_checkout_precedes_checkin(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    guardian_id = create_authorized_guardian(
        verification_session,
        child_id,
    )

    check_in_response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": "2026-10-17T10:00:00",
        },
    )

    assert check_in_response.status_code == 201
    attendance_id = UUID(check_in_response.json()["attendance_id"])

    response = client.post(
        "/api/check-outs",
        headers=headers,
        json={
            "attendance_id": str(attendance_id),
            "guardian_id": str(guardian_id),
            "occurred_at": "2026-10-17T09:30:00",
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Check-out cannot occur before check-in",
    }

    verification_session.expire_all()

    attendance = verification_session.get(
        AttendanceModel,
        attendance_id,
    )

    assert attendance is not None
    assert attendance.checked_out_at is None
    assert verification_session.query(AttendanceModel).count() == 1


def test_update_ministry_settings_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.patch(
        "/api/admin/settings",
        json={"pager_required": False},
    )

    assert response.status_code == 401


def test_update_ministry_settings_rejects_invalid_token(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.patch(
        "/api/admin/settings",
        headers={
            "Authorization": "Bearer invalid-token",
        },
        json={"pager_required": False},
    )

    assert response.status_code == 401


def test_admin_settings_rejects_token_for_unknown_user(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )

    token = token_service.create_access_token(uuid4())

    response = client.patch(
        "/api/admin/settings",
        json={"pager_required": False},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_admin_settings_rejects_authenticated_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    verification_session.add(
        MinistrySettingsModel(
            id=1,
            pager_required=True,
        )
    )
    verification_session.commit()

    user_id = uuid4()

    verification_session.add(
        UserModel(
            id=user_id,
            username="reception.volunteer",
            password_hash="test-hash",
            is_active=True,
            role="volunteer",
        )
    )
    verification_session.commit()

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )

    token = token_service.create_access_token(user_id)

    response = client.patch(
        "/api/admin/settings",
        json={"pager_required": False},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403

    verification_session.expire_all()
    settings = verification_session.get(MinistrySettingsModel, 1)

    assert settings is not None
    assert settings.pager_required is True


def test_admin_settings_returns_404_when_settings_missing(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    user_id = uuid4()

    verification_session.add(
        UserModel(
            id=user_id,
            username="reception.admin",
            password_hash="test-hash",
            is_active=True,
            role="admin",
        )
    )
    verification_session.commit()

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )

    token = token_service.create_access_token(user_id)

    response = client.patch(
        "/api/admin/settings",
        json={"pager_required": False},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Ministry settings not found"


def test_admin_settings_rejects_token_for_inactive_user(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    user_id = uuid4()

    verification_session.add(
        UserModel(
            id=user_id,
            username="inactive.admin",
            password_hash="test-hash",
            is_active=False,
        )
    )
    verification_session.commit()

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )

    token = token_service.create_access_token(user_id)

    response = client.patch(
        "/api/admin/settings",
        json={"pager_required": False},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == ("Invalid or expired authentication token")


def test_admin_settings_rejects_invalid_jwt_signature(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    token_service = JwtTokenService(
        secret_key="different-test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )

    token = token_service.create_access_token(uuid4())

    response = client.patch(
        "/api/admin/settings",
        json={"pager_required": False},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == ("Invalid or expired authentication token")
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_admin_settings_rejects_expired_jwt(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )

    token = token_service.create_access_token(uuid4())

    payload = jwt.decode(
        token,
        "test-secret-key-with-at-least-32-bytes",
        algorithms=["HS256"],
        options={"verify_exp": False},
    )

    payload["exp"] = datetime(2020, 1, 1, tzinfo=UTC)

    expired_token = jwt.encode(
        payload,
        "test-secret-key-with-at-least-32-bytes",
        algorithm="HS256",
    )

    response = client.patch(
        "/api/admin/settings",
        json={"pager_required": False},
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == ("Invalid or expired authentication token")
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_login_returns_access_token_for_valid_credentials(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    user_id = uuid4()
    password = "strong-test-password"

    verification_session.add(
        UserModel(
            id=user_id,
            username="reception.admin",
            password_hash=PasswordHasher().hash(password),
            is_active=True,
            role="admin",
        )
    )
    verification_session.commit()

    response = client.post(
        "/api/auth/login",
        json={
            "username": "reception.admin",
            "password": password,
        },
    )

    assert response.status_code == 200

    body = response.json()

    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str)
    assert body["role"] == "admin"

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )

    assert token_service.decode_access_token(body["access_token"]) == user_id


def test_login_returns_volunteer_role(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    password = "strong-test-password"

    verification_session.add(
        UserModel(
            id=uuid4(),
            username="reception.volunteer",
            password_hash=PasswordHasher().hash(password),
            is_active=True,
            role="volunteer",
        )
    )
    verification_session.commit()

    response = client.post(
        "/api/auth/login",
        json={
            "username": "reception.volunteer",
            "password": password,
        },
    )

    assert response.status_code == 200

    body = response.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str)
    assert body["role"] == "volunteer"


def test_login_rejects_incorrect_password(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    verification_session.add(
        UserModel(
            id=uuid4(),
            username="reception.admin",
            password_hash=PasswordHasher().hash("correct-password"),
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.post(
        "/api/auth/login",
        json={
            "username": "reception.admin",
            "password": "wrong-password",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_login_rejects_unknown_username(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.post(
        "/api/auth/login",
        json={
            "username": "unknown.user",
            "password": "any-password",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_login_rejects_inactive_user(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    password = "correct-password"

    verification_session.add(
        UserModel(
            id=uuid4(),
            username="inactive.admin",
            password_hash=PasswordHasher().hash(password),
            is_active=False,
        )
    )
    verification_session.commit()

    response = client.post(
        "/api/auth/login",
        json={
            "username": "inactive.admin",
            "password": password,
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_admin_can_update_pager_required(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    verification_session.add(
        MinistrySettingsModel(
            id=1,
            pager_required=True,
        )
    )
    verification_session.commit()

    user_id = uuid4()

    verification_session.add(
        UserModel(
            id=user_id,
            username="settings.admin",
            password_hash="test-hash",
            is_active=True,
            role="admin",
        )
    )
    verification_session.commit()

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )
    token = token_service.create_access_token(user_id)

    response = client.patch(
        "/api/admin/settings",
        json={"pager_required": False},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200

    verification_session.expire_all()
    settings = verification_session.get(MinistrySettingsModel, 1)

    assert settings is not None
    assert settings.pager_required is False


def test_admin_settings_rejects_invalid_pager_required(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    verification_session.add(MinistrySettingsModel(id=1, pager_required=True))

    user_id = uuid4()
    verification_session.add(
        UserModel(
            id=user_id,
            username="validation.admin",
            password_hash="test-hash",
            is_active=True,
            role="admin",
        )
    )
    verification_session.commit()

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )
    token = token_service.create_access_token(user_id)

    response = client.patch(
        "/api/admin/settings",
        json={"pager_required": "false"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422

    verification_session.expire_all()
    settings = verification_session.get(MinistrySettingsModel, 1)

    assert settings is not None
    assert settings.pager_required is True


def test_admin_settings_rolls_back_when_commit_fails(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    verification_session.add(MinistrySettingsModel(id=1, pager_required=True))

    user_id = uuid4()
    verification_session.add(
        UserModel(
            id=user_id,
            username="rollback.admin",
            password_hash="test-hash",
            is_active=True,
            role="admin",
        )
    )
    verification_session.commit()

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )
    token = token_service.create_access_token(user_id)

    with (
        patch.object(Session, "commit", side_effect=RuntimeError("Database error")),
        patch.object(Session, "rollback", autospec=True) as rollback_mock,
    ):
        response = client.patch(
            "/api/admin/settings",
            json={"pager_required": False},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 500
        rollback_mock.assert_called_once()

    verification_session.expire_all()
    settings = verification_session.get(MinistrySettingsModel, 1)
    assert settings is not None
    assert settings.pager_required is True


def test_check_in_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    child_id, session_id = create_check_in_scenario(verification_session)
    verification_session.commit()

    response = client.post(
        "/api/check-ins",
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": "2026-10-17T09:30:00",
        },
    )

    assert response.status_code == 401


def test_check_out_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    response = client.post(
        "/api/check-outs",
        json={
            "attendance_id": str(uuid4()),
            "guardian_id": str(uuid4()),
            "occurred_at": "2026-10-17T11:00:00",
        },
    )

    assert response.status_code == 401


def test_register_child_requires_authentication(api_client):
    client, _ = api_client

    response = client.post("/api/children", json={})

    assert response.status_code == 401


def test_create_service_requires_authentication(api_client):
    client, _ = api_client

    response = client.post("/api/services", json={})

    assert response.status_code == 401


def test_create_service_allows_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")

    response = client.post(
        "/api/services",
        headers=headers,
        json={
            "name": "Culto 08/11/2026",
            "starts_at": "2026-11-08T09:00:00",
            "ends_at": "2026-11-08T11:00:00",
        },
    )

    assert response.status_code == 201
    assert UUID(response.json()["service_id"])


def test_create_room_requires_authentication(api_client):
    client, _ = api_client
    response = client.post("/api/rooms", json={})
    assert response.status_code == 401


def test_create_room_rejects_volunteer(api_client):
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.post(
        "/api/rooms",
        headers=headers,
        json={},
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "recurrence_data",
    [
        {"frequency": "yearly"},
        {"frequency": "daily"},
        {"frequency": "monthly"},
        {"frequency": "weekly"},
        {
            "frequency": "weekly",
            "start_date": "2026-11-25",
            "weekday": 6,
        },
        {
            "frequency": "daily",
            "start_date": "2026-11-25",
            "weekday": 2,
        },
        {
            "frequency": "monthly",
            "start_date": "2026-11-25",
            "weekday": 2,
        },
        {
            "frequency": "weekly",
            "weekday": 7,
        },
        {
            "frequency": "weekly",
            "weekday": -1,
        },
    ],
)
def test_create_recurring_service_schedule_rejects_invalid_recurrence(
    api_client: tuple[TestClient, Session],
    recurrence_data: dict[str, object],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.post(
        "/api/admin/recurring-services",
        headers=headers,
        json={
            "name": "Culto Inválido",
            "starts_at": "18:00",
            "ends_at": "20:00",
            **recurrence_data,
        },
    )

    assert response.status_code == 422

    schedules = verification_session.scalars(
        select(RecurringServiceScheduleModel)
    ).all()

    assert schedules == []


@pytest.mark.parametrize(
    ("frequency", "expected_weekday", "expected_day_of_month"),
    [
        ("daily", None, None),
        ("weekly", 2, None),
        ("monthly", None, 25),
    ],
)
def test_create_recurring_service_schedule_with_frequency(
    api_client: tuple[TestClient, Session],
    frequency: str,
    expected_weekday: int | None,
    expected_day_of_month: int | None,
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.post(
        "/api/admin/recurring-services",
        headers=headers,
        json={
            "name": "Culto de Teste",
            "frequency": frequency,
            "start_date": "2026-11-25",
            "starts_at": "18:00",
            "ends_at": "20:00",
        },
    )

    assert response.status_code == 201

    body = response.json()

    assert body == {
        "id": body["id"],
        "name": "Culto de Teste",
        "frequency": frequency,
        "start_date": "2026-11-25",
        "weekday": expected_weekday,
        "day_of_month": expected_day_of_month,
        "starts_at": "18:00:00",
        "ends_at": "20:00:00",
        "is_active": True,
    }

    schedule = verification_session.get(
        RecurringServiceScheduleModel,
        body["id"],
    )

    assert schedule is not None
    assert schedule.name == "Culto de Teste"
    assert schedule.frequency == frequency
    assert schedule.start_date == date(2026, 11, 25)
    assert schedule.weekday == expected_weekday
    assert schedule.day_of_month == expected_day_of_month
    assert schedule.starts_at == time(18, 0)
    assert schedule.ends_at == time(20, 0)
    assert schedule.is_active is True

    list_response = client.get(
        "/api/admin/recurring-services",
        headers=headers,
    )

    assert list_response.status_code == 200
    assert list_response.json() == [body]


def test_create_recurring_service_schedule(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.post(
        "/api/admin/recurring-services",
        headers=headers,
        json={
            "name": "Culto da Manhã",
            "weekday": 6,
            "starts_at": "09:00",
            "ends_at": "11:00",
        },
    )

    assert response.status_code == 201

    data = response.json()
    assert isinstance(data["id"], int)
    assert data["name"] == "Culto da Manhã"
    assert data["weekday"] == 6
    assert data["starts_at"] == "09:00:00"
    assert data["ends_at"] == "11:00:00"
    assert data["is_active"] is True

    saved = verification_session.get(
        RecurringServiceScheduleModel,
        data["id"],
    )
    assert saved is not None
    assert saved.name == "Culto da Manhã"


def test_create_recurring_service_schedule_rejects_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.post(
        "/api/admin/recurring-services",
        headers=headers,
        json={
            "name": "Culto da Manhã",
            "weekday": 6,
            "starts_at": "09:00",
            "ends_at": "11:00",
        },
    )

    assert response.status_code == 403
    assert verification_session.query(RecurringServiceScheduleModel).count() == 0


@pytest.mark.parametrize(
    ("starts_at", "ends_at"),
    [
        ("11:00", "09:00"),
        ("09:00", "09:00"),
    ],
)
def test_create_recurring_service_schedule_rejects_invalid_times(
    api_client: tuple[TestClient, Session],
    starts_at: str,
    ends_at: str,
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.post(
        "/api/admin/recurring-services",
        headers=headers,
        json={
            "name": "Culto da Manhã",
            "weekday": 6,
            "starts_at": starts_at,
            "ends_at": ends_at,
        },
    )

    assert response.status_code == 422
    assert verification_session.query(RecurringServiceScheduleModel).count() == 0


@pytest.mark.parametrize(
    (
        "frequency",
        "expected_weekday",
        "expected_day_of_month",
    ),
    [
        ("daily", None, None),
        ("weekly", 6, None),
        ("monthly", None, 29),
    ],
)
def test_update_recurring_service_schedule_changes_start_date(
    api_client: tuple[TestClient, Session],
    frequency: str,
    expected_weekday: int | None,
    expected_day_of_month: int | None,
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    create_response = client.post(
        "/api/admin/recurring-services",
        headers=headers,
        json={
            "name": "Culto de Teste",
            "frequency": frequency,
            "start_date": "2026-11-25",
            "starts_at": "18:00",
            "ends_at": "20:00",
        },
    )

    assert create_response.status_code == 201

    schedule_id = create_response.json()["id"]

    response = client.patch(
        f"/api/admin/recurring-services/{schedule_id}",
        headers=headers,
        json={"start_date": "2026-11-29"},
    )

    assert response.status_code == 200

    assert response.json() == {
        "id": schedule_id,
        "name": "Culto de Teste",
        "frequency": frequency,
        "start_date": "2026-11-29",
        "weekday": expected_weekday,
        "day_of_month": expected_day_of_month,
        "starts_at": "18:00:00",
        "ends_at": "20:00:00",
        "is_active": True,
    }

    schedule = verification_session.get(
        RecurringServiceScheduleModel,
        schedule_id,
    )

    assert schedule is not None
    assert schedule.frequency == frequency
    assert schedule.start_date == date(2026, 11, 29)
    assert schedule.weekday == expected_weekday
    assert schedule.day_of_month == expected_day_of_month


@pytest.mark.parametrize(
    "updates",
    [
        {"frequency": "yearly"},
        {"frequency": None},
        {"frequency": "daily"},
        {"frequency": "monthly"},
        {"weekday": None},
        {"weekday": 7},
        {"starts_at": None},
        {"ends_at": None},
        {"is_active": None},
        {
            "start_date": "2026-11-25",
            "weekday": 6,
        },
    ],
)
def test_update_recurring_service_schedule_rejects_invalid_recurrence(
    api_client: tuple[TestClient, Session],
    updates: dict[str, object],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    schedule = RecurringServiceScheduleModel(
        name="Culto da Manhã",
        weekday=6,
        starts_at=time(9, 0),
        ends_at=time(11, 0),
        is_active=True,
    )

    verification_session.add(schedule)
    verification_session.commit()

    response = client.patch(
        f"/api/admin/recurring-services/{schedule.id}",
        headers=headers,
        json={
            "name": "Nome Alterado",
            **updates,
        },
    )

    assert response.status_code == 422

    verification_session.refresh(schedule)

    assert schedule.name == "Culto da Manhã"
    assert schedule.frequency == "weekly"
    assert schedule.start_date is None
    assert schedule.weekday == 6
    assert schedule.day_of_month is None
    assert schedule.starts_at == time(9, 0)
    assert schedule.ends_at == time(11, 0)
    assert schedule.is_active is True


@pytest.mark.parametrize(
    ("frequency", "expected_day_of_month"),
    [
        ("daily", None),
        ("monthly", 25),
    ],
)
def test_update_legacy_recurring_service_schedule(
    api_client: tuple[TestClient, Session],
    frequency: str,
    expected_day_of_month: int | None,
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    schedule = RecurringServiceScheduleModel(
        name="Culto da Manhã",
        weekday=6,
        starts_at=time(9, 0),
        ends_at=time(11, 0),
        is_active=True,
    )

    verification_session.add(schedule)
    verification_session.commit()

    response = client.patch(
        f"/api/admin/recurring-services/{schedule.id}",
        headers=headers,
        json={
            "frequency": frequency,
            "start_date": "2026-11-25",
        },
    )

    assert response.status_code == 200

    assert response.json() == {
        "id": schedule.id,
        "name": "Culto da Manhã",
        "frequency": frequency,
        "start_date": "2026-11-25",
        "weekday": None,
        "day_of_month": expected_day_of_month,
        "starts_at": "09:00:00",
        "ends_at": "11:00:00",
        "is_active": True,
    }

    verification_session.refresh(schedule)

    assert schedule.frequency == frequency
    assert schedule.start_date == date(2026, 11, 25)
    assert schedule.weekday is None
    assert schedule.day_of_month == expected_day_of_month


@pytest.mark.parametrize(
    (
        "initial_frequency",
        "target_frequency",
        "expected_weekday",
        "expected_day_of_month",
    ),
    [
        ("weekly", "daily", None, None),
        ("weekly", "monthly", None, 25),
        ("daily", "weekly", 2, None),
        ("daily", "monthly", None, 25),
        ("monthly", "weekly", 2, None),
        ("monthly", "daily", None, None),
    ],
)
def test_update_recurring_service_schedule_changes_frequency(
    api_client: tuple[TestClient, Session],
    initial_frequency: str,
    target_frequency: str,
    expected_weekday: int | None,
    expected_day_of_month: int | None,
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    create_response = client.post(
        "/api/admin/recurring-services",
        headers=headers,
        json={
            "name": "Culto de Teste",
            "frequency": initial_frequency,
            "start_date": "2026-11-25",
            "starts_at": "18:00",
            "ends_at": "20:00",
        },
    )

    assert create_response.status_code == 201

    schedule_id = create_response.json()["id"]

    response = client.patch(
        f"/api/admin/recurring-services/{schedule_id}",
        headers=headers,
        json={"frequency": target_frequency},
    )

    assert response.status_code == 200

    assert response.json() == {
        "id": schedule_id,
        "name": "Culto de Teste",
        "frequency": target_frequency,
        "start_date": "2026-11-25",
        "weekday": expected_weekday,
        "day_of_month": expected_day_of_month,
        "starts_at": "18:00:00",
        "ends_at": "20:00:00",
        "is_active": True,
    }

    schedule = verification_session.get(
        RecurringServiceScheduleModel,
        schedule_id,
    )

    assert schedule is not None
    assert schedule.frequency == target_frequency
    assert schedule.start_date == date(2026, 11, 25)
    assert schedule.weekday == expected_weekday
    assert schedule.day_of_month == expected_day_of_month


def test_update_recurring_service_schedule(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    schedule = RecurringServiceScheduleModel(
        name="Culto da Manhã",
        weekday=6,
        starts_at=time(9, 0),
        ends_at=time(11, 0),
        is_active=True,
    )
    verification_session.add(schedule)
    verification_session.commit()

    response = client.patch(
        f"/api/admin/recurring-services/{schedule.id}",
        headers=headers,
        json={
            "name": "Culto da Noite",
            "starts_at": "18:00",
            "ends_at": "20:00",
            "is_active": False,
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": schedule.id,
        "name": "Culto da Noite",
        "frequency": "weekly",
        "start_date": None,
        "weekday": 6,
        "day_of_month": None,
        "starts_at": "18:00:00",
        "ends_at": "20:00:00",
        "is_active": False,
    }

    verification_session.refresh(schedule)
    assert schedule.name == "Culto da Noite"
    assert schedule.is_active is False


def test_update_recurring_service_schedule_rejects_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    schedule = RecurringServiceScheduleModel(
        name="Culto da Manhã",
        weekday=6,
        starts_at=time(9, 0),
        ends_at=time(11, 0),
        is_active=True,
    )
    verification_session.add(schedule)
    verification_session.commit()

    response = client.patch(
        f"/api/admin/recurring-services/{schedule.id}",
        headers=headers,
        json={"is_active": False},
    )

    assert response.status_code == 403

    verification_session.refresh(schedule)
    assert schedule.is_active is True


@pytest.mark.parametrize(
    "updates",
    [
        {"starts_at": "12:00"},
        {"ends_at": "08:00"},
        {"ends_at": "09:00"},
    ],
)
def test_update_recurring_service_schedule_rejects_invalid_times(
    api_client: tuple[TestClient, Session],
    updates: dict[str, str],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    schedule = RecurringServiceScheduleModel(
        name="Culto da Manhã",
        weekday=6,
        starts_at=time(9, 0),
        ends_at=time(11, 0),
        is_active=True,
    )
    verification_session.add(schedule)
    verification_session.commit()

    response = client.patch(
        f"/api/admin/recurring-services/{schedule.id}",
        headers=headers,
        json=updates,
    )

    assert response.status_code == 422

    verification_session.refresh(schedule)
    assert schedule.starts_at == time(9, 0)
    assert schedule.ends_at == time(11, 0)


def test_update_recurring_service_schedule_returns_404_when_not_found(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.patch(
        "/api/admin/recurring-services/999999",
        headers=headers,
        json={"is_active": False},
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Recurring service schedule not found",
    }


def test_list_rooms_requires_authentication(api_client):
    client, _ = api_client
    response = client.get("/api/rooms")
    assert response.status_code == 401


def test_create_session_requires_authentication(api_client):
    client, _ = api_client
    response = client.post("/api/sessions", json={})
    assert response.status_code == 401


def test_create_session_rejects_volunteer(api_client):
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.post(
        "/api/sessions",
        headers=headers,
        json={},
    )

    assert response.status_code == 403


def test_get_child_details_returns_child_and_guardians(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()
    guardian_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Maria Silva",
                birth_date=date(2021, 5, 10),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="Ana Silva",
                phone="82999999999",
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    verification_session.add(
        ChildGuardianModel(
            id=uuid4(),
            child_id=child_id,
            guardian_id=guardian_id,
            relationship="Mother",
            authorized_pickup=True,
        )
    )
    verification_session.commit()

    response = client.get(
        f"/api/children/{child_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": str(child_id),
        "family_id": str(family_id),
        "full_name": "Maria Silva",
        "birth_date": "2021-05-10",
        "guardians": [
            {
                "id": str(guardian_id),
                "full_name": "Ana Silva",
                "phone": "82999999999",
                "relationship": "Mother",
                "authorized_pickup": True,
                "is_active": True,
            }
        ],
    }


def test_get_child_details_returns_404_when_child_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    child_id = uuid4()

    response = client.get(
        f"/api/children/{child_id}",
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Child not found",
    }


def test_get_child_details_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    child_id = uuid4()

    response = client.get(
        f"/api/children/{child_id}",
    )

    assert response.status_code == 401


def test_add_existing_guardian_to_child(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    child_family_id = uuid4()
    guardian_family_id = uuid4()
    child_id = uuid4()
    guardian_id = uuid4()

    verification_session.add_all(
        [
            FamilyModel(id=child_family_id, is_active=True),
            FamilyModel(id=guardian_family_id, is_active=True),
        ]
    )
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=child_family_id,
                full_name="Test Child",
                birth_date=date(2021, 1, 1),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=guardian_family_id,
                full_name="Maria Silva",
                is_active=True,
            ),
        ]
    )
    verification_session.commit()

    response = client.post(
        f"/api/children/{child_id}/guardians",
        headers=headers,
        json={
            "guardian_id": str(guardian_id),
            "relationship": "Grandmother",
            "authorized_pickup": True,
        },
    )

    assert response.status_code == 201

    data = response.json()
    link_id = UUID(data["link_id"])

    link = verification_session.get(ChildGuardianModel, link_id)

    assert link is not None
    assert link.child_id == child_id
    assert link.guardian_id == guardian_id
    assert link.relationship == "Grandmother"
    assert link.authorized_pickup is True


def test_add_child_guardian_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    child_id = uuid4()
    guardian_id = uuid4()

    response = client.post(
        f"/api/children/{child_id}/guardians",
        json={
            "guardian_id": str(guardian_id),
            "relationship": "Grandmother",
            "authorized_pickup": True,
        },
    )

    assert response.status_code == 401
    assert verification_session.query(ChildGuardianModel).count() == 0


def test_add_child_guardian_returns_409_for_duplicate_link(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()
    guardian_id = uuid4()
    existing_link_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Test Child",
                birth_date=date(2021, 1, 1),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="Maria Silva",
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    verification_session.add(
        ChildGuardianModel(
            id=existing_link_id,
            child_id=child_id,
            guardian_id=guardian_id,
            relationship="Mother",
            authorized_pickup=False,
        )
    )
    verification_session.commit()

    response = client.post(
        f"/api/children/{child_id}/guardians",
        headers=headers,
        json={
            "guardian_id": str(guardian_id),
            "relationship": "Grandmother",
            "authorized_pickup": True,
        },
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Guardian already linked to child",
    }

    verification_session.expire_all()

    links = verification_session.scalars(select(ChildGuardianModel)).all()

    assert len(links) == 1
    assert links[0].id == existing_link_id
    assert links[0].relationship == "Mother"
    assert links[0].authorized_pickup is False


def test_add_child_guardian_returns_404_when_child_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.post(
        f"/api/children/{uuid4()}/guardians",
        headers=headers,
        json={
            "guardian_id": str(uuid4()),
            "relationship": "Grandmother",
            "authorized_pickup": True,
        },
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Child not found",
    }

    assert (
        verification_session.scalar(
            select(func.count()).select_from(ChildGuardianModel)
        )
        == 0
    )


def test_add_child_guardian_returns_404_when_guardian_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add(
        ChildModel(
            id=child_id,
            family_id=family_id,
            full_name="Test Child",
            birth_date=date(2021, 1, 1),
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.post(
        f"/api/children/{child_id}/guardians",
        headers=headers,
        json={
            "guardian_id": str(uuid4()),
            "relationship": "Grandmother",
            "authorized_pickup": True,
        },
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Guardian not found",
    }

    assert (
        verification_session.scalar(
            select(func.count()).select_from(ChildGuardianModel)
        )
        == 0
    )


def test_add_child_guardian_defaults_to_unauthorized_pickup(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()
    guardian_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Test Child",
                birth_date=date(2021, 1, 1),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="Maria Silva",
                is_active=True,
            ),
        ]
    )
    verification_session.commit()

    response = client.post(
        f"/api/children/{child_id}/guardians",
        headers=headers,
        json={
            "guardian_id": str(guardian_id),
            "relationship": "Grandmother",
        },
    )

    assert response.status_code == 201

    link_id = UUID(response.json()["link_id"])

    verification_session.expire_all()
    link = verification_session.get(ChildGuardianModel, link_id)

    assert link is not None
    assert link.authorized_pickup is False
    assert link.relationship == "Grandmother"


def test_add_new_guardian_to_existing_child_via_api(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add(
        ChildModel(
            id=child_id,
            family_id=family_id,
            full_name="Test Child",
            birth_date=date(2021, 1, 1),
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.post(
        f"/api/children/{child_id}/guardians",
        headers=headers,
        json={
            "full_name": "Ana Silva",
            "phone": "82999999999",
            "relationship": "Grandmother",
        },
    )

    assert response.status_code == 201

    link_id = UUID(response.json()["link_id"])

    verification_session.expire_all()

    link = verification_session.get(ChildGuardianModel, link_id)
    assert link is not None

    guardian = verification_session.get(
        GuardianModel,
        link.guardian_id,
    )
    assert guardian is not None
    assert guardian.family_id == family_id
    assert guardian.full_name == "Ana Silva"
    assert guardian.phone == "82999999999"

    assert link.child_id == child_id
    assert link.relationship == "Grandmother"
    assert link.authorized_pickup is False

    assert (
        verification_session.scalar(select(func.count()).select_from(FamilyModel)) == 1
    )

    assert (
        verification_session.scalar(select(func.count()).select_from(ChildModel)) == 1
    )


def test_add_child_guardian_rejects_ambiguous_input(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()
    guardian_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Test Child",
                birth_date=date(2021, 1, 1),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="Existing Guardian",
                is_active=True,
            ),
        ]
    )
    verification_session.commit()

    response = client.post(
        f"/api/children/{child_id}/guardians",
        headers=headers,
        json={
            "guardian_id": str(guardian_id),
            "full_name": "New Guardian",
            "relationship": "Grandmother",
        },
    )

    assert response.status_code == 422

    verification_session.expire_all()

    assert (
        verification_session.scalar(
            select(func.count()).select_from(ChildGuardianModel)
        )
        == 0
    )

    assert (
        verification_session.scalar(select(func.count()).select_from(GuardianModel))
        == 1
    )


def test_add_child_guardian_rejects_missing_guardian_input(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.post(
        f"/api/children/{uuid4()}/guardians",
        headers=headers,
        json={
            "relationship": "Grandmother",
            "authorized_pickup": True,
        },
    )

    assert response.status_code == 422

    assert (
        verification_session.scalar(select(func.count()).select_from(GuardianModel))
        == 0
    )

    assert (
        verification_session.scalar(
            select(func.count()).select_from(ChildGuardianModel)
        )
        == 0
    )


def test_update_child_guardian_pickup_authorization_via_api(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()
    guardian_id = uuid4()
    link_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Test Child",
                birth_date=date(2021, 1, 1),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="Existing Guardian",
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    verification_session.add(
        ChildGuardianModel(
            id=link_id,
            child_id=child_id,
            guardian_id=guardian_id,
            relationship="Uncle",
            authorized_pickup=False,
        )
    )
    verification_session.commit()

    response = client.patch(
        f"/api/children/{child_id}/guardians/{guardian_id}",
        headers=headers,
        json={
            "authorized_pickup": True,
        },
    )

    assert response.status_code == 200

    verification_session.expire_all()

    link = verification_session.get(
        ChildGuardianModel,
        link_id,
    )

    assert link is not None
    assert link.relationship == "Uncle"
    assert link.authorized_pickup is True


def test_update_child_guardian_clears_relationship_via_api(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()
    guardian_id = uuid4()
    link_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Test Child",
                birth_date=date(2021, 1, 1),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="Existing Guardian",
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    verification_session.add(
        ChildGuardianModel(
            id=link_id,
            child_id=child_id,
            guardian_id=guardian_id,
            relationship="Uncle",
            authorized_pickup=True,
        )
    )
    verification_session.commit()

    response = client.patch(
        f"/api/children/{child_id}/guardians/{guardian_id}",
        headers=headers,
        json={
            "relationship": None,
        },
    )

    assert response.status_code == 200

    verification_session.expire_all()

    link = verification_session.get(
        ChildGuardianModel,
        link_id,
    )

    assert link is not None
    assert link.relationship is None
    assert link.authorized_pickup is True


def test_update_child_guardian_returns_404_for_missing_link(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.patch(
        f"/api/children/{uuid4()}/guardians/{uuid4()}",
        headers=headers,
        json={
            "authorized_pickup": True,
        },
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Child guardian link not found",
    }


def test_update_child_guardian_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.patch(
        f"/api/children/{uuid4()}/guardians/{uuid4()}",
        json={
            "authorized_pickup": True,
        },
    )

    assert response.status_code == 401


def test_update_child_guardian_rejects_null_pickup_authorization(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.patch(
        f"/api/children/{uuid4()}/guardians/{uuid4()}",
        headers=headers,
        json={
            "authorized_pickup": None,
        },
    )

    assert response.status_code == 422


def test_update_child_guardian_rejects_empty_patch(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.patch(
        f"/api/children/{uuid4()}/guardians/{uuid4()}",
        headers=headers,
        json={},
    )

    assert response.status_code == 422


def test_delete_child_guardian_returns_204(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    family = FamilyModel(
        id=uuid4(),
        is_active=True,
    )
    verification_session.add(family)
    verification_session.flush()

    child = ChildModel(
        id=uuid4(),
        family_id=family.id,
        full_name="Maria Silva",
        birth_date=date(2021, 5, 10),
        is_active=True,
    )

    guardian = GuardianModel(
        id=uuid4(),
        family_id=family.id,
        full_name="João Silva",
        is_active=True,
    )

    verification_session.add_all([child, guardian])
    verification_session.flush()

    link = ChildGuardianModel(
        id=uuid4(),
        child_id=child.id,
        guardian_id=guardian.id,
        relationship="Uncle",
        authorized_pickup=True,
    )

    verification_session.add(link)
    verification_session.commit()

    link_id = link.id
    child_id = child.id
    guardian_id = guardian.id

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.delete(
        f"/api/children/{child.id}/guardians/{guardian.id}",
        headers=headers,
    )

    assert response.status_code == 204
    assert response.content == b""

    verification_session.expire_all()

    assert verification_session.get(ChildGuardianModel, link_id) is None
    assert verification_session.get(ChildModel, child_id) is not None
    assert verification_session.get(GuardianModel, guardian_id) is not None


def test_delete_nonexistent_child_guardian_returns_404(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.delete(
        f"/api/children/{uuid4()}/guardians/{uuid4()}",
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Child guardian link not found",
    }


def test_delete_child_guardian_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.delete(
        f"/api/children/{uuid4()}/guardians/{uuid4()}",
    )

    assert response.status_code == 401


def test_get_child_attendance_history_returns_empty_list(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        ChildModel(
            id=child_id,
            family_id=family_id,
            full_name="Maria Silva",
            birth_date=date(2021, 5, 10),
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.get(
        f"/api/children/{child_id}/attendance",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_get_child_attendance_history_returns_404_when_child_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    child_id = uuid4()

    response = client.get(
        f"/api/children/{child_id}/attendance",
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Child not found",
    }


def test_get_child_attendance_history_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    child_id = uuid4()

    response = client.get(
        f"/api/children/{child_id}/attendance",
    )

    assert response.status_code == 401


def test_get_child_attendance_history_returns_attendance_details(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()
    guardian_id = uuid4()
    service_id = uuid4()
    room_id = uuid4()
    session_id = uuid4()
    attendance_id = uuid4()

    service_starts_at = datetime(2026, 10, 25, 9, 0)
    checked_in_at = datetime(2026, 10, 25, 9, 10)
    checked_out_at = datetime(2026, 10, 25, 11, 0)

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Maria Silva",
                birth_date=date(2021, 5, 10),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="Ana Silva",
                phone="82999999999",
                is_active=True,
            ),
            ServiceModel(
                id=service_id,
                name="Sunday Morning",
                starts_at=service_starts_at,
                ends_at=None,
            ),
            RoomModel(
                id=room_id,
                name="Kids 4-6",
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    verification_session.add(
        SessionModel(
            id=session_id,
            service_id=service_id,
            room_id=room_id,
            name="Kids 4-6",
            min_age_years=4,
            max_age_years=6,
            status="CLOSED",
        )
    )
    verification_session.flush()

    verification_session.add(
        AttendanceModel(
            id=attendance_id,
            child_id=child_id,
            session_id=session_id,
            checked_in_at=checked_in_at,
            checked_out_at=checked_out_at,
            checked_out_by_guardian_id=guardian_id,
        )
    )
    verification_session.commit()

    response = client.get(
        f"/api/children/{child_id}/attendance",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "attendance_id": str(attendance_id),
            "child_id": str(child_id),
            "service_name": "Sunday Morning",
            "service_starts_at": "2026-10-25T09:00:00",
            "room_name": "Kids 4-6",
            "checked_in_at": "2026-10-25T09:10:00",
            "checked_out_at": "2026-10-25T11:00:00",
            "checked_out_by_guardian_name": "Ana Silva",
        }
    ]


def test_list_service_attendances_returns_present_children(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()
    service_id = uuid4()
    room_id = uuid4()
    session_id = uuid4()
    attendance_id = uuid4()

    checked_in_at = datetime(2026, 10, 25, 9, 10)

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Maria Silva",
                birth_date=date(2021, 5, 10),
                is_active=True,
            ),
            ServiceModel(
                id=service_id,
                name="Sunday Morning",
                starts_at=datetime(2026, 10, 25, 9, 0),
                ends_at=None,
            ),
            RoomModel(
                id=room_id,
                name="Kids 4-6",
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    verification_session.add(
        SessionModel(
            id=session_id,
            service_id=service_id,
            room_id=room_id,
            name="Kids 4-6 Morning",
            min_age_years=4,
            max_age_years=6,
            status="OPEN",
        )
    )
    verification_session.flush()

    verification_session.add(
        AttendanceModel(
            id=attendance_id,
            child_id=child_id,
            session_id=session_id,
            checked_in_at=checked_in_at,
            checked_out_at=None,
            checked_out_by_guardian_id=None,
        )
    )
    verification_session.commit()

    response = client.get(
        f"/api/services/{service_id}/attendances",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "attendance_id": str(attendance_id),
            "service_id": str(service_id),
            "child_id": str(child_id),
            "child_name": "Maria Silva",
            "room_id": str(room_id),
            "room_name": "Kids 4-6",
            "pager_code": None,
            "checked_in_at": checked_in_at.isoformat(),
            "checked_out_at": None,
        }
    ]


def test_list_service_attendances_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get(
        f"/api/services/{uuid4()}/attendances",
    )

    assert response.status_code == 401


def test_list_service_attendances_returns_empty_list_for_service_without_attendances(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    service_id = uuid4()

    verification_session.add(
        ServiceModel(
            id=service_id,
            name="Sunday Morning",
            starts_at=datetime(2026, 10, 25, 9, 0),
            ends_at=None,
        )
    )
    verification_session.commit()

    response = client.get(
        f"/api/services/{service_id}/attendances",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_list_service_attendances_returns_404_when_service_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    nonexistent_service_id = uuid4()

    response = client.get(
        f"/api/services/{nonexistent_service_id}/attendances",
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Service not found",
    }


def test_list_families_returns_family_matching_child_name(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        ChildModel(
            id=child_id,
            family_id=family_id,
            full_name="Maria Silva",
            birth_date=date(2021, 5, 10),
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.get(
        "/api/families",
        params={"name": "mArIa"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(family_id),
            "is_active": True,
        }
    ]


def test_list_families_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get(
        "/api/families",
        params={"name": "maria"},
    )

    assert response.status_code == 401


def test_list_families_returns_family_matching_guardian_name(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    guardian_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        GuardianModel(
            id=guardian_id,
            family_id=family_id,
            full_name="João Oliveira",
            phone="82999999999",
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.get(
        "/api/families",
        params={"name": "oLiVeIrA"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(family_id),
            "is_active": True,
        }
    ]


def test_list_families_returns_empty_list_when_no_matches(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.get(
        "/api/families",
        params={"name": "inexistente"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_get_family_details_returns_children_and_guardians(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    child_id = uuid4()
    guardian_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name="Maria Silva",
                birth_date=date(2021, 5, 10),
                is_active=True,
            ),
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="João Silva",
                phone="82999999999",
                is_active=True,
            ),
        ]
    )
    verification_session.commit()

    response = client.get(
        f"/api/families/{family_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": str(family_id),
        "is_active": True,
        "children": [
            {
                "id": str(child_id),
                "full_name": "Maria Silva",
                "birth_date": "2021-05-10",
                "is_active": True,
            }
        ],
        "guardians": [
            {
                "id": str(guardian_id),
                "full_name": "João Silva",
                "phone": "82999999999",
                "is_active": True,
            }
        ],
    }


def test_get_family_details_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get(f"/api/families/{uuid4()}")

    assert response.status_code == 401


def test_get_family_details_returns_404_for_unknown_family(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.get(
        f"/api/families/{uuid4()}",
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Family not found"}


def test_get_family_details_returns_empty_members_for_empty_family(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.commit()

    response = client.get(
        f"/api/families/{family_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": str(family_id),
        "is_active": True,
        "children": [],
        "guardians": [],
    }


def test_list_guardians_returns_matching_guardians(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    guardian_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add_all(
        [
            GuardianModel(
                id=guardian_id,
                family_id=family_id,
                full_name="Maria Oliveira",
                phone="82999999999",
                is_active=True,
            ),
            GuardianModel(
                id=uuid4(),
                family_id=family_id,
                full_name="João Silva",
                is_active=True,
            ),
        ]
    )
    verification_session.commit()

    response = client.get(
        "/api/guardians",
        params={"name": "mArIa"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(guardian_id),
            "family_id": str(family_id),
            "full_name": "Maria Oliveira",
            "phone": "82999999999",
            "is_active": True,
        }
    ]


def test_list_guardians_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get(
        "/api/guardians",
        params={"name": "Maria"},
    )

    assert response.status_code == 401


def test_list_guardians_returns_empty_list_when_no_matches(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.get(
        "/api/guardians",
        params={"name": "Nonexistent Guardian"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_list_guardians_requires_name_parameter(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.get(
        "/api/guardians",
        headers=headers,
    )

    assert response.status_code == 422


def test_get_guardian_details_returns_children_across_families(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    guardian_family_id = uuid4()
    other_family_id = uuid4()
    guardian_id = uuid4()
    first_child_id = uuid4()
    second_child_id = uuid4()

    verification_session.add_all(
        [
            FamilyModel(id=guardian_family_id, is_active=True),
            FamilyModel(id=other_family_id, is_active=True),
        ]
    )
    verification_session.flush()

    verification_session.add_all(
        [
            GuardianModel(
                id=guardian_id,
                family_id=guardian_family_id,
                full_name="Maria Oliveira",
                phone="82999999999",
                is_active=True,
            ),
            ChildModel(
                id=first_child_id,
                family_id=guardian_family_id,
                full_name="Ana Oliveira",
                birth_date=date(2020, 5, 10),
                is_active=True,
            ),
            ChildModel(
                id=second_child_id,
                family_id=other_family_id,
                full_name="Pedro Silva",
                birth_date=date(2021, 8, 15),
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    verification_session.add_all(
        [
            ChildGuardianModel(
                id=uuid4(),
                child_id=first_child_id,
                guardian_id=guardian_id,
                relationship="Mother",
                authorized_pickup=True,
            ),
            ChildGuardianModel(
                id=uuid4(),
                child_id=second_child_id,
                guardian_id=guardian_id,
                relationship="Aunt",
                authorized_pickup=False,
            ),
        ]
    )
    verification_session.commit()

    response = client.get(
        f"/api/guardians/{guardian_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": str(guardian_id),
        "family_id": str(guardian_family_id),
        "full_name": "Maria Oliveira",
        "phone": "82999999999",
        "is_active": True,
        "children": [
            {
                "id": str(first_child_id),
                "family_id": str(guardian_family_id),
                "full_name": "Ana Oliveira",
                "birth_date": "2020-05-10",
                "is_active": True,
                "relationship": "Mother",
                "authorized_pickup": True,
            },
            {
                "id": str(second_child_id),
                "family_id": str(other_family_id),
                "full_name": "Pedro Silva",
                "birth_date": "2021-08-15",
                "is_active": True,
                "relationship": "Aunt",
                "authorized_pickup": False,
            },
        ],
    }


def test_get_guardian_details_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get(f"/api/guardians/{uuid4()}")

    assert response.status_code == 401


def test_get_guardian_details_returns_404_for_unknown_guardian(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.get(
        f"/api/guardians/{uuid4()}",
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Guardian not found",
    }


def test_get_guardian_details_returns_empty_children_when_unlinked(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    family_id = uuid4()
    guardian_id = uuid4()

    verification_session.add(FamilyModel(id=family_id, is_active=True))
    verification_session.flush()

    verification_session.add(
        GuardianModel(
            id=guardian_id,
            family_id=family_id,
            full_name="João Oliveira",
            phone="82999999999",
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.get(
        f"/api/guardians/{guardian_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": str(guardian_id),
        "family_id": str(family_id),
        "full_name": "João Oliveira",
        "phone": "82999999999",
        "is_active": True,
        "children": [],
    }


def test_update_child_name_via_api(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    family_id = uuid4()
    child_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        ChildModel(
            id=child_id,
            family_id=family_id,
            full_name="Maria Silva",
            birth_date=date(2021, 5, 10),
            is_active=True,
        )
    )
    verification_session.commit()

    headers = create_authenticated_headers(verification_session)

    response = client.patch(
        f"/api/children/{child_id}",
        headers=headers,
        json={"full_name": "Maria Oliveira"},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}

    # Refresh the ORM object to read the committed database state.
    verification_session.expire_all()

    saved_child = verification_session.get(ChildModel, child_id)

    assert saved_child is not None
    assert saved_child.full_name == "Maria Oliveira"
    assert saved_child.birth_date == date(2021, 5, 10)
    assert saved_child.family_id == family_id
    assert saved_child.is_active is True


def test_update_child_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    family_id = uuid4()
    child_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        ChildModel(
            id=child_id,
            family_id=family_id,
            full_name="Maria Silva",
            birth_date=date(2021, 5, 10),
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.patch(
        f"/api/children/{child_id}",
        json={"full_name": "Maria Oliveira"},
    )

    assert response.status_code == 401

    verification_session.expire_all()
    saved_child = verification_session.get(ChildModel, child_id)

    assert saved_child is not None
    assert saved_child.full_name == "Maria Silva"


def test_update_child_returns_404_when_child_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(verification_session)
    nonexistent_child_id = uuid4()

    response = client.patch(
        f"/api/children/{nonexistent_child_id}",
        headers=headers,
        json={"full_name": "Maria Oliveira"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Child not found"}

    assert verification_session.get(ChildModel, nonexistent_child_id) is None


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"full_name": ""},
        {"full_name": "   "},
        {"full_name": None},
        {"birth_date": None},
        {"birth_date": "not-a-date"},
    ],
)
def test_update_child_rejects_invalid_payload(
    api_client: tuple[TestClient, Session],
    payload: dict[str, object],
) -> None:
    client, verification_session = api_client

    family_id = uuid4()
    child_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        ChildModel(
            id=child_id,
            family_id=family_id,
            full_name="Maria Silva",
            birth_date=date(2021, 5, 10),
            is_active=True,
        )
    )
    verification_session.commit()

    headers = create_authenticated_headers(verification_session)

    response = client.patch(
        f"/api/children/{child_id}",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422

    verification_session.expire_all()
    saved_child = verification_session.get(ChildModel, child_id)

    assert saved_child is not None
    assert saved_child.full_name == "Maria Silva"
    assert saved_child.birth_date == date(2021, 5, 10)
    assert saved_child.family_id == family_id
    assert saved_child.is_active is True


def test_update_child_birth_date_via_api(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    family_id = uuid4()
    child_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        ChildModel(
            id=child_id,
            family_id=family_id,
            full_name="Maria Silva",
            birth_date=date(2021, 5, 10),
            is_active=True,
        )
    )
    verification_session.commit()

    headers = create_authenticated_headers(verification_session)

    response = client.patch(
        f"/api/children/{child_id}",
        headers=headers,
        json={"birth_date": "2020-08-15"},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}

    verification_session.expire_all()
    saved_child = verification_session.get(ChildModel, child_id)

    assert saved_child is not None
    assert saved_child.birth_date == date(2020, 8, 15)
    assert saved_child.full_name == "Maria Silva"
    assert saved_child.family_id == family_id
    assert saved_child.is_active is True


def test_update_guardian_changes_name(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    family = Family()
    guardian = Guardian(
        family_id=family.id,
        full_name="Ana Silva",
        phone="82999999999",
    )

    FamilyRepository(session).add(family)
    session.flush()
    GuardianRepository(session).add(guardian)
    session.commit()

    headers = create_authenticated_headers(session)

    response = client.patch(
        f"/api/guardians/{guardian.id}",
        json={"full_name": "Ana Oliveira"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}

    session.expire_all()
    saved_guardian = GuardianRepository(session).get(guardian.id)

    assert saved_guardian is not None
    assert saved_guardian.full_name == "Ana Oliveira"
    assert saved_guardian.phone == "82999999999"
    assert saved_guardian.family_id == family.id
    assert saved_guardian.is_active is True


def test_update_guardian_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    family = Family()
    guardian = Guardian(
        family_id=family.id,
        full_name="Ana Silva",
        phone="82999999999",
    )

    FamilyRepository(session).add(family)
    session.flush()
    GuardianRepository(session).add(guardian)
    session.commit()

    response = client.patch(
        f"/api/guardians/{guardian.id}",
        json={"full_name": "Ana Oliveira"},
    )

    assert response.status_code == 401

    session.expire_all()
    saved_guardian = GuardianRepository(session).get(guardian.id)

    assert saved_guardian is not None
    assert saved_guardian.full_name == "Ana Silva"


def test_update_guardian_returns_404_when_guardian_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session)
    nonexistent_guardian_id = uuid4()

    response = client.patch(
        f"/api/guardians/{nonexistent_guardian_id}",
        json={"full_name": "Ana Oliveira"},
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Guardian not found"}


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"full_name": ""},
        {"full_name": "   "},
        {"full_name": None},
        {"full_name": 123},
        {"phone": 123},
    ],
)
def test_update_guardian_rejects_invalid_payload(
    api_client: tuple[TestClient, Session],
    payload: dict[str, object],
) -> None:
    client, session = api_client

    family = Family()
    guardian = Guardian(
        family_id=family.id,
        full_name="Ana Silva",
        phone="82999999999",
    )

    FamilyRepository(session).add(family)
    session.flush()
    GuardianRepository(session).add(guardian)
    session.commit()

    headers = create_authenticated_headers(session)

    response = client.patch(
        f"/api/guardians/{guardian.id}",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 422

    session.expire_all()
    saved_guardian = GuardianRepository(session).get(guardian.id)

    assert saved_guardian is not None
    assert saved_guardian.full_name == "Ana Silva"
    assert saved_guardian.phone == "82999999999"


def test_update_guardian_can_remove_phone(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    family = Family()
    guardian = Guardian(
        family_id=family.id,
        full_name="Ana Silva",
        phone="82999999999",
    )

    FamilyRepository(session).add(family)
    session.flush()
    GuardianRepository(session).add(guardian)
    session.commit()

    headers = create_authenticated_headers(session)

    response = client.patch(
        f"/api/guardians/{guardian.id}",
        json={"phone": None},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}

    session.expire_all()
    saved_guardian = GuardianRepository(session).get(guardian.id)

    assert saved_guardian is not None
    assert saved_guardian.phone is None
    assert saved_guardian.full_name == "Ana Silva"
    assert saved_guardian.family_id == family.id
    assert saved_guardian.is_active is True


def test_update_family_admin_can_deactivate_family(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    family = Family(is_active=True)
    FamilyRepository(session).add(family)
    session.commit()

    headers = create_authenticated_headers(session, role="admin")

    response = client.patch(
        f"/api/families/{family.id}",
        json={"is_active": False},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}

    session.expire_all()
    saved_family = FamilyRepository(session).get(family.id)

    assert saved_family is not None
    assert saved_family.is_active is False


def test_update_family_admin_can_reactivate_family(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    family = Family(is_active=False)
    FamilyRepository(session).add(family)
    session.commit()

    headers = create_authenticated_headers(session, role="admin")

    response = client.patch(
        f"/api/families/{family.id}",
        json={"is_active": True},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}

    session.expire_all()
    saved_family = FamilyRepository(session).get(family.id)

    assert saved_family is not None
    assert saved_family.id == family.id
    assert saved_family.is_active is True


def test_update_family_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    family = Family(is_active=True)
    FamilyRepository(session).add(family)
    session.commit()

    response = client.patch(
        f"/api/families/{family.id}",
        json={"is_active": False},
    )

    assert response.status_code == 401

    session.expire_all()
    saved_family = FamilyRepository(session).get(family.id)

    assert saved_family is not None
    assert saved_family.is_active is True


def test_update_family_forbids_volunteers(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    family = Family(is_active=True)
    FamilyRepository(session).add(family)
    session.commit()

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    response = client.patch(
        f"/api/families/{family.id}",
        json={"is_active": False},
        headers=headers,
    )

    assert response.status_code == 403

    session.expire_all()
    saved_family = FamilyRepository(session).get(family.id)

    assert saved_family is not None
    assert saved_family.is_active is True


def test_update_family_returns_404_when_family_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="admin")

    response = client.patch(
        f"/api/families/{uuid4()}",
        json={"is_active": False},
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Family not found"}


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"is_active": None},
        {"is_active": "invalid"},
        {"is_active": 2},
        {"is_active": []},
    ],
)
def test_update_family_rejects_invalid_payload(
    api_client: tuple[TestClient, Session],
    payload: dict[str, object],
) -> None:
    client, session = api_client

    family = Family(is_active=True)
    FamilyRepository(session).add(family)
    session.commit()

    headers = create_authenticated_headers(session, role="admin")

    response = client.patch(
        f"/api/families/{family.id}",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 422

    session.expire_all()
    saved_family = FamilyRepository(session).get(family.id)

    assert saved_family is not None
    assert saved_family.is_active is True


def test_create_user_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    response = client.post(
        "/api/users",
        json={
            "username": "volunteer.maria",
            "password": "SecurePassword123!",
        },
    )

    assert response.status_code == 401

    saved_user = session.query(UserModel).filter_by(username="volunteer.maria").first()

    assert saved_user is None


def test_volunteer_cannot_create_user(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    response = client.post(
        "/api/users",
        json={
            "username": "volunteer.maria",
            "password": "SecurePassword123!",
        },
        headers=headers,
    )

    assert response.status_code == 403

    saved_user = session.query(UserModel).filter_by(username="volunteer.maria").first()

    assert saved_user is None


def test_create_user_rejects_duplicate_username(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    existing_user_id = uuid4()

    session.add(
        UserModel(
            id=existing_user_id,
            username="volunteer.maria",
            password_hash="existing-hash",
            is_active=True,
            role="volunteer",
        )
    )
    session.commit()

    response = client.post(
        "/api/users",
        json={
            "username": "VOLUNTEER.MARIA",
            "password": "AnotherSecurePassword123!",
        },
        headers=headers,
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Username already exists"

    users = session.scalars(
        select(UserModel).where(func.lower(UserModel.username) == "volunteer.maria")
    ).all()

    assert len(users) == 1
    assert users[0].id == existing_user_id


@pytest.mark.parametrize(
    "username,password,expected_detail",
    [
        (
            "   ",
            "SecurePassword123!",
            "Username cannot be blank",
        ),
        (
            "volunteer.maria",
            "short",
            "Password must contain at least 12 characters",
        ),
        (
            "volunteer.maria",
            " " * 12,
            "Password cannot contain only whitespace",
        ),
    ],
)
def test_create_user_rejects_invalid_input(
    api_client: tuple[TestClient, Session],
    username: str,
    password: str,
    expected_detail: str,
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    response = client.post(
        "/api/users",
        json={
            "username": username,
            "password": password,
        },
        headers=headers,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == expected_detail

    users = session.scalars(
        select(UserModel).where(UserModel.username == "volunteer.maria")
    ).all()

    assert users == []


def test_admin_can_deactivate_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    user_id = uuid4()

    session.add(
        UserModel(
            id=user_id,
            username="volunteer.maria",
            password_hash="existing-hash",
            is_active=True,
            role="volunteer",
        )
    )
    session.commit()

    response = client.patch(
        f"/api/users/{user_id}/status",
        json={"is_active": False},
        headers=headers,
    )

    assert response.status_code == 200

    response_data = response.json()

    assert response_data["id"] == str(user_id)
    assert response_data["is_active"] is False
    assert response_data["username"] == "volunteer.maria"
    assert response_data["role"] == "volunteer"
    assert "password_hash" not in response_data

    session.expire_all()

    saved_user = session.get(UserModel, user_id)

    assert saved_user is not None
    assert saved_user.is_active is False
    assert saved_user.username == "volunteer.maria"
    assert saved_user.role == "volunteer"


def test_admin_can_reactivate_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    user_id = uuid4()

    session.add(
        UserModel(
            id=user_id,
            username="volunteer.maria",
            password_hash="existing-hash",
            is_active=False,
            role="volunteer",
        )
    )
    session.commit()

    response = client.patch(
        f"/api/users/{user_id}/status",
        json={"is_active": True},
        headers=headers,
    )

    assert response.status_code == 200

    response_data = response.json()

    assert response_data["id"] == str(user_id)
    assert response_data["username"] == "volunteer.maria"
    assert response_data["role"] == "volunteer"
    assert response_data["is_active"] is True
    assert "password_hash" not in response_data

    session.expire_all()

    saved_user = session.get(UserModel, user_id)

    assert saved_user is not None
    assert saved_user.is_active is True
    assert saved_user.username == "volunteer.maria"
    assert saved_user.password_hash == "existing-hash"
    assert saved_user.role == "volunteer"


def test_update_user_status_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    user_id = uuid4()

    session.add(
        UserModel(
            id=user_id,
            username="volunteer.maria",
            password_hash="existing-hash",
            is_active=True,
            role="volunteer",
        )
    )
    session.commit()

    response = client.patch(
        f"/api/users/{user_id}/status",
        json={"is_active": False},
    )

    assert response.status_code == 401

    session.expire_all()

    saved_user = session.get(UserModel, user_id)

    assert saved_user is not None
    assert saved_user.is_active is True


def test_volunteer_cannot_update_user_status(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    user_id = uuid4()

    session.add(
        UserModel(
            id=user_id,
            username="volunteer.maria",
            password_hash="existing-hash",
            is_active=True,
            role="volunteer",
        )
    )
    session.commit()

    response = client.patch(
        f"/api/users/{user_id}/status",
        json={"is_active": False},
        headers=headers,
    )

    assert response.status_code == 403

    session.expire_all()

    saved_user = session.get(UserModel, user_id)

    assert saved_user is not None
    assert saved_user.is_active is True


def test_update_user_status_returns_404_when_user_not_found(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    nonexistent_user_id = uuid4()

    response = client.patch(
        f"/api/users/{nonexistent_user_id}/status",
        json={"is_active": False},
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "User not found"

    assert session.get(UserModel, nonexistent_user_id) is None


def test_update_user_status_requires_is_active_field(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    user_id = uuid4()

    session.add(
        UserModel(
            id=user_id,
            username="volunteer.maria",
            password_hash="existing-hash",
            is_active=True,
            role="volunteer",
        )
    )
    session.commit()

    response = client.patch(
        f"/api/users/{user_id}/status",
        json={},
        headers=headers,
    )

    assert response.status_code == 422

    session.expire_all()

    saved_user = session.get(UserModel, user_id)

    assert saved_user is not None
    assert saved_user.is_active is True


def test_update_user_status_rejects_invalid_is_active(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    user_id = uuid4()

    session.add(
        UserModel(
            id=user_id,
            username="volunteer.maria",
            password_hash="existing-hash",
            is_active=True,
            role="volunteer",
        )
    )
    session.commit()

    response = client.patch(
        f"/api/users/{user_id}/status",
        json={"is_active": "invalid"},
        headers=headers,
    )

    assert response.status_code == 422

    session.expire_all()

    saved_user = session.get(UserModel, user_id)

    assert saved_user is not None
    assert saved_user.is_active is True


def test_deactivated_volunteer_cannot_use_existing_token(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    volunteer_headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    admin_headers = create_authenticated_headers(
        session,
        role="admin",
    )

    # Confirm that the volunteer's token initially works.
    response = client.get(
        "/api/families",
        params={"name": "Test"},
        headers=volunteer_headers,
    )

    assert response.status_code == 200, response.json()

    # Locate the volunteer associated with the token.
    volunteer = session.execute(
        select(UserModel).where(
            UserModel.role == "volunteer",
        )
    ).scalar_one()

    # Deactivate the volunteer using the administrative endpoint.
    response = client.patch(
        f"/api/users/{volunteer.id}/status",
        json={"is_active": False},
        headers=admin_headers,
    )

    assert response.status_code == 200

    # The previously issued token must no longer grant access.
    response = client.get(
        "/api/families",
        headers=volunteer_headers,
    )

    assert response.status_code == 401


def test_deactivated_volunteer_cannot_login(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    password = "SecurePassword123!"
    user_id = uuid4()

    session.add(
        UserModel(
            id=user_id,
            username="volunteer.maria",
            password_hash=PasswordHasher().hash(password),
            is_active=False,
            role="volunteer",
        )
    )
    session.commit()

    response = client.post(
        "/api/auth/login",
        json={
            "username": "volunteer.maria",
            "password": password,
        },
    )

    assert response.status_code == 401
    assert "access_token" not in response.json()

    session.expire_all()

    saved_user = session.get(UserModel, user_id)

    assert saved_user is not None
    assert saved_user.is_active is False


def test_admin_can_list_users(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    volunteer_id = uuid4()

    session.add(
        UserModel(
            id=volunteer_id,
            username="volunteer.maria",
            password_hash="existing-hash",
            is_active=False,
            role="volunteer",
        )
    )
    session.commit()

    response = client.get(
        "/api/users",
        headers=headers,
    )

    assert response.status_code == 200

    users = response.json()

    assert isinstance(users, list)

    volunteer = next(user for user in users if user["id"] == str(volunteer_id))

    assert volunteer["username"] == "volunteer.maria"
    assert volunteer["role"] == "volunteer"
    assert volunteer["is_active"] is False

    assert any(user["role"] == "admin" for user in users)

    assert all("password_hash" not in user and "password" not in user for user in users)


def test_list_users_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _session = api_client

    response = client.get("/api/users")

    assert response.status_code == 401


def test_volunteer_cannot_list_users(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    response = client.get(
        "/api/users",
        headers=headers,
    )

    assert response.status_code == 403


def test_change_own_password_requires_authentication(api_client) -> None:
    client, _session = api_client

    response = client.patch(
        "/api/users/me/password",
        json={
            "current_password": "CurrentPassword123!",
            "new_password": "NewSecurePassword123!",
        },
    )

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["volunteer", "admin"])
def test_change_own_password_updates_password_hash(
    api_client,
    role: str,
) -> None:
    client, session = api_client

    current_password = "CurrentPassword123!"
    new_password = "NewSecurePassword123!"

    headers = create_authenticated_headers(session, role=role)

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )
    user_id = token_service.decode_access_token(
        headers["Authorization"].removeprefix("Bearer ")
    )

    user = session.get(UserModel, user_id)
    assert user is not None

    hasher = PasswordHasher()
    user.password_hash = hasher.hash(current_password)
    session.commit()

    response = client.patch(
        "/api/users/me/password",
        headers=headers,
        json={
            "current_password": current_password,
            "new_password": new_password,
        },
    )

    assert response.status_code == 204

    session.refresh(user)

    assert hasher.verify(new_password, user.password_hash)
    assert not hasher.verify(current_password, user.password_hash)


def test_change_own_password_rejects_wrong_current_password(
    api_client,
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="volunteer")

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )
    user_id = token_service.decode_access_token(
        headers["Authorization"].removeprefix("Bearer ")
    )

    user = session.get(UserModel, user_id)
    assert user is not None

    hasher = PasswordHasher()
    user.password_hash = hasher.hash("CorrectPassword123!")
    session.commit()

    original_hash = user.password_hash

    response = client.patch(
        "/api/users/me/password",
        headers=headers,
        json={
            "current_password": "WrongPassword123!",
            "new_password": "NewSecurePassword123!",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Current password is incorrect"

    session.refresh(user)

    assert user.password_hash == original_hash
    assert hasher.verify("CorrectPassword123!", user.password_hash)


def test_change_own_password_rejects_short_new_password(
    api_client,
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="volunteer")

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )
    user_id = token_service.decode_access_token(
        headers["Authorization"].removeprefix("Bearer ")
    )

    user = session.get(UserModel, user_id)
    assert user is not None

    hasher = PasswordHasher()
    current_password = "CurrentPassword123!"
    user.password_hash = hasher.hash(current_password)
    session.commit()

    original_hash = user.password_hash

    response = client.patch(
        "/api/users/me/password",
        headers=headers,
        json={
            "current_password": current_password,
            "new_password": "short",
        },
    )

    assert response.status_code == 422

    session.refresh(user)

    assert user.password_hash == original_hash
    assert hasher.verify(current_password, user.password_hash)


def test_change_own_password_requires_new_password(
    api_client,
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    response = client.patch(
        "/api/users/me/password",
        headers=headers,
        json={
            "current_password": "CurrentPassword123!",
        },
    )

    assert response.status_code == 422


def test_change_own_password_rejects_whitespace_only_password(
    api_client,
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="volunteer")

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )
    user_id = token_service.decode_access_token(
        headers["Authorization"].removeprefix("Bearer ")
    )

    user = session.get(UserModel, user_id)
    assert user is not None

    hasher = PasswordHasher()
    current_password = "CurrentPassword123!"
    user.password_hash = hasher.hash(current_password)
    session.commit()

    original_hash = user.password_hash

    response = client.patch(
        "/api/users/me/password",
        headers=headers,
        json={
            "current_password": current_password,
            "new_password": "                ",
        },
    )

    assert response.status_code == 422

    session.refresh(user)

    assert user.password_hash == original_hash
    assert hasher.verify(current_password, user.password_hash)


def test_change_own_password_requires_current_password(
    api_client,
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    response = client.patch(
        "/api/users/me/password",
        headers=headers,
        json={
            "new_password": "NewSecurePassword123!",
        },
    )

    assert response.status_code == 422

    errors = response.json()["detail"]
    assert any(
        error["loc"] == ["body", "current_password"] and error["type"] == "missing"
        for error in errors
    )


def test_change_own_password_rejects_inactive_user(
    api_client,
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    token_service = JwtTokenService(
        secret_key="test-secret-key-with-at-least-32-bytes",
        access_token_ttl=timedelta(minutes=30),
    )
    user_id = token_service.decode_access_token(
        headers["Authorization"].removeprefix("Bearer ")
    )

    user = session.get(UserModel, user_id)
    assert user is not None

    hasher = PasswordHasher()
    user.password_hash = hasher.hash("CurrentPassword123!")
    user.is_active = False
    session.commit()

    original_hash = user.password_hash

    response = client.patch(
        "/api/users/me/password",
        headers=headers,
        json={
            "current_password": "CurrentPassword123!",
            "new_password": "NewSecurePassword123!",
        },
    )

    assert response.status_code == 401

    session.refresh(user)
    assert user.password_hash == original_hash


def test_list_services_filters_by_date_and_orders_by_start_time(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    morning_id = uuid4()
    evening_id = uuid4()

    verification_session.add_all(
        [
            ServiceModel(
                id=evening_id,
                name="Culto da Noite",
                starts_at=datetime(2026, 11, 22, 19, 0),
                ends_at=datetime(2026, 11, 22, 21, 0),
            ),
            ServiceModel(
                id=uuid4(),
                name="Culto de Outro Dia",
                starts_at=datetime(2026, 11, 29, 9, 0),
                ends_at=datetime(2026, 11, 29, 11, 0),
            ),
            ServiceModel(
                id=morning_id,
                name="Culto da Manhã",
                starts_at=datetime(2026, 11, 22, 9, 0),
                ends_at=datetime(2026, 11, 22, 11, 0),
            ),
        ]
    )
    verification_session.commit()

    response = client.get(
        "/api/services",
        params={"date": "2026-11-22"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "service_id": str(morning_id),
            "name": "Culto da Manhã",
            "starts_at": "2026-11-22T09:00:00",
            "ends_at": "2026-11-22T11:00:00",
        },
        {
            "service_id": str(evening_id),
            "name": "Culto da Noite",
            "starts_at": "2026-11-22T19:00:00",
            "ends_at": "2026-11-22T21:00:00",
        },
    ]


def test_list_services_returns_empty_list_for_date_without_services(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    response = client.get(
        "/api/services",
        params={"date": "2026-11-22"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_list_services_without_date_returns_all_services(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    service_id = uuid4()
    verification_session.add(
        ServiceModel(
            id=service_id,
            name="Culto Especial",
            starts_at=datetime(2026, 11, 22, 19, 0),
            ends_at=None,
        )
    )
    verification_session.commit()

    response = client.get("/api/services", headers=headers)

    assert response.status_code == 200
    assert response.json() == [
        {
            "service_id": str(service_id),
            "name": "Culto Especial",
            "starts_at": "2026-11-22T19:00:00",
            "ends_at": None,
        }
    ]


def test_list_services_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get("/api/services")

    assert response.status_code == 401


def test_list_sessions_filters_by_service(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    service_id = uuid4()
    other_service_id = uuid4()
    nursery_room_id = uuid4()
    children_room_id = uuid4()
    nursery_session_id = uuid4()
    children_session_id = uuid4()

    verification_session.add_all(
        [
            ServiceModel(
                id=service_id,
                name="Culto de Domingo",
                starts_at=datetime(2026, 11, 22, 9, 0),
                ends_at=None,
            ),
            ServiceModel(
                id=other_service_id,
                name="Outro Culto",
                starts_at=datetime(2026, 11, 29, 9, 0),
                ends_at=None,
            ),
            RoomModel(
                id=nursery_room_id,
                name="Berçário",
                normalized_name="bercario",
                is_active=True,
            ),
            RoomModel(
                id=children_room_id,
                name="Infantil",
                normalized_name="infantil",
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    verification_session.add_all(
        [
            SessionModel(
                id=children_session_id,
                service_id=service_id,
                room_id=children_room_id,
                name="Infantil",
                min_age_years=3,
                max_age_years=6,
                status="scheduled",
            ),
            SessionModel(
                id=nursery_session_id,
                service_id=service_id,
                room_id=nursery_room_id,
                name="Berçário",
                min_age_years=0,
                max_age_years=2,
                status="scheduled",
            ),
            SessionModel(
                id=uuid4(),
                service_id=other_service_id,
                room_id=nursery_room_id,
                name="Outro Berçário",
                min_age_years=0,
                max_age_years=2,
                status="scheduled",
            ),
        ]
    )
    verification_session.commit()

    response = client.get(
        "/api/sessions",
        params={"service_id": str(service_id)},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "session_id": str(nursery_session_id),
            "service_id": str(service_id),
            "room_id": str(nursery_room_id),
            "name": "Berçário",
            "min_age_years": 0,
            "max_age_years": 2,
            "status": "scheduled",
        },
        {
            "session_id": str(children_session_id),
            "service_id": str(service_id),
            "room_id": str(children_room_id),
            "name": "Infantil",
            "min_age_years": 3,
            "max_age_years": 6,
            "status": "scheduled",
        },
    ]


def test_list_sessions_returns_404_for_unknown_service(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    response = client.get(
        "/api/sessions",
        params={"service_id": str(uuid4())},
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Service not found"


def test_list_sessions_returns_empty_list_for_service_without_sessions(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)
    service_id = uuid4()

    verification_session.add(
        ServiceModel(
            id=service_id,
            name="Culto Especial",
            starts_at=datetime(2026, 11, 22, 19, 0),
            ends_at=None,
        )
    )
    verification_session.commit()

    response = client.get(
        "/api/sessions",
        params={"service_id": str(service_id)},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_list_sessions_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get(
        "/api/sessions",
        params={"service_id": str(uuid4())},
    )

    assert response.status_code == 401


def test_get_admin_settings_returns_current_settings(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    verification_session.add(MinistrySettingsModel(pager_required=True))
    verification_session.commit()

    response = client.get(
        "/api/admin/settings",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {
        "pager_required": True,
    }


def test_get_admin_settings_rejects_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.get(
        "/api/admin/settings",
        headers=headers,
    )

    assert response.status_code == 403


def test_list_recurring_services_returns_schedules_ordered(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    evening = RecurringServiceScheduleModel(
        name="Culto da Noite",
        weekday=6,
        starts_at=time(18, 0),
        ends_at=time(20, 0),
        is_active=True,
    )
    morning = RecurringServiceScheduleModel(
        name="Culto da Manhã",
        weekday=6,
        starts_at=time(9, 0),
        ends_at=time(11, 0),
        is_active=False,
    )

    verification_session.add_all([evening, morning])
    verification_session.commit()

    response = client.get(
        "/api/admin/recurring-services",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": morning.id,
            "name": "Culto da Manhã",
            "frequency": "weekly",
            "start_date": None,
            "weekday": 6,
            "day_of_month": None,
            "starts_at": "09:00:00",
            "ends_at": "11:00:00",
            "is_active": False,
        },
        {
            "id": evening.id,
            "name": "Culto da Noite",
            "frequency": "weekly",
            "start_date": None,
            "weekday": 6,
            "day_of_month": None,
            "starts_at": "18:00:00",
            "ends_at": "20:00:00",
            "is_active": True,
        },
    ]


def test_list_recurring_services_returns_empty_list(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.get(
        "/api/admin/recurring-services",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_create_service_rejects_room_without_age_range(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    verification_session.add(
        RoomModel(
            id=uuid4(),
            name="Sala sem configuração",
            normalized_name="sala sem configuracao",
            is_active=True,
            min_age_years=None,
            max_age_years=None,
        )
    )
    verification_session.commit()

    response = client.post(
        "/api/services",
        headers=headers,
        json={
            "name": "Culto 22/11/2026",
            "starts_at": "2026-11-22T09:00:00",
        },
    )

    assert response.status_code == 409
    assert "age range" in response.json()["detail"]

    services = verification_session.scalars(select(ServiceModel)).all()

    sessions = verification_session.scalars(select(SessionModel)).all()

    assert services == []
    assert sessions == []


def test_create_service_rolls_back_when_session_creation_fails(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    verification_session.add(
        RoomModel(
            id=uuid4(),
            name="Sala Infantil",
            normalized_name="sala infantil",
            is_active=True,
            min_age_years=3,
            max_age_years=5,
        )
    )
    verification_session.commit()

    with patch(
        "church_city_kids.api.main.SqlAlchemyCreateServiceRepository.add_session",
        side_effect=RuntimeError("Simulated session persistence failure"),
    ):
        response = client.post(
            "/api/services",
            headers=headers,
            json={
                "name": "Culto 22/11/2026",
                "starts_at": "2026-11-22T09:00:00",
            },
        )

    assert response.status_code == 500

    services = verification_session.scalars(select(ServiceModel)).all()

    sessions = verification_session.scalars(select(SessionModel)).all()

    assert services == []
    assert sessions == []


def test_update_room_via_api(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    room = RoomModel(
        id=uuid4(),
        name="Sala 1",
        normalized_name="sala 1",
        is_active=True,
        min_age_years=3,
        max_age_years=5,
    )
    verification_session.add(room)
    verification_session.commit()

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.patch(
        f"/api/rooms/{room.id}",
        headers=headers,
        json={
            "name": "Berçário",
            "min_age_years": 2,
            "max_age_years": 3,
        },
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}

    verification_session.refresh(room)

    assert room.name == "Berçário"
    assert room.normalized_name == "berçário"
    assert room.min_age_years == 2
    assert room.max_age_years == 3
    assert room.is_active is True


def test_update_room_preserves_fields_not_provided(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    room = RoomModel(
        id=uuid4(),
        name="Sala 1",
        normalized_name="sala 1",
        is_active=True,
        min_age_years=3,
        max_age_years=5,
    )
    verification_session.add(room)
    verification_session.commit()

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.patch(
        f"/api/rooms/{room.id}",
        headers=headers,
        json={"name": "Sala Infantil"},
    )

    assert response.status_code == 200

    verification_session.refresh(room)

    assert room.name == "Sala Infantil"
    assert room.min_age_years == 3
    assert room.max_age_years == 5


def test_update_room_returns_404_when_room_does_not_exist(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.patch(
        f"/api/rooms/{uuid4()}",
        headers=headers,
        json={"name": "Berçário"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Room not found"}


def test_update_room_rejects_duplicate_name(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    first_room = RoomModel(
        id=uuid4(),
        name="Sala 1",
        normalized_name="sala 1",
        is_active=True,
    )
    second_room = RoomModel(
        id=uuid4(),
        name="Sala 2",
        normalized_name="sala 2",
        is_active=True,
    )

    verification_session.add_all([first_room, second_room])
    verification_session.commit()

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.patch(
        f"/api/rooms/{second_room.id}",
        headers=headers,
        json={"name": "Sala 1"},
    )

    assert response.status_code == 409

    verification_session.refresh(second_room)
    assert second_room.name == "Sala 2"


def test_update_room_rejects_invalid_age_range(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    room = RoomModel(
        id=uuid4(),
        name="Sala 1",
        normalized_name="sala 1",
        is_active=True,
        min_age_years=3,
        max_age_years=5,
    )
    verification_session.add(room)
    verification_session.commit()

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.patch(
        f"/api/rooms/{room.id}",
        headers=headers,
        json={
            "min_age_years": 7,
            "max_age_years": 5,
        },
    )

    assert response.status_code == 422

    verification_session.refresh(room)
    assert room.min_age_years == 3
    assert room.max_age_years == 5


def test_update_room_rejects_empty_patch(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.patch(
        f"/api/rooms/{uuid4()}",
        headers=headers,
        json={},
    )

    assert response.status_code == 422


def test_update_room_rejects_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.patch(
        f"/api/rooms/{uuid4()}",
        headers=headers,
        json={"name": "Berçário"},
    )

    assert response.status_code == 403


def test_update_room_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.patch(
        f"/api/rooms/{uuid4()}",
        json={"name": "Berçário"},
    )

    assert response.status_code == 401


def test_update_room_does_not_modify_existing_sessions(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    service_id = uuid4()
    room_id = uuid4()
    session_id = uuid4()

    verification_session.add(
        ServiceModel(
            id=service_id,
            name="Culto de Domingo",
            starts_at=datetime(2026, 11, 22, 9, 0),
        )
    )
    verification_session.flush()

    room = RoomModel(
        id=room_id,
        name="Sala 1",
        normalized_name="sala 1",
        is_active=True,
        min_age_years=3,
        max_age_years=5,
    )

    verification_session.add(room)
    verification_session.flush()

    existing_session = SessionModel(
        id=session_id,
        service_id=service_id,
        room_id=room_id,
        name="Sala 1",
        min_age_years=3,
        max_age_years=5,
        status="scheduled",
    )

    verification_session.add(existing_session)
    verification_session.commit()

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.patch(
        f"/api/rooms/{room_id}",
        headers=headers,
        json={
            "name": "Sala Infantil",
            "min_age_years": 2,
            "max_age_years": 6,
        },
    )

    assert response.status_code == 200

    verification_session.refresh(existing_session)

    assert existing_session.name == "Sala 1"
    assert existing_session.min_age_years == 3
    assert existing_session.max_age_years == 5


def test_admin_can_create_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    initial_user_count = session.query(UserModel).count()

    response = client.post(
        "/api/volunteers",
        json={"full_name": "  Maria Oliveira  "},
        headers=headers,
    )

    assert response.status_code == 201

    response_data = response.json()

    volunteer_id = UUID(response_data["id"])

    assert response_data == {
        "id": str(volunteer_id),
        "full_name": "Maria Oliveira",
        "is_active": True,
    }

    session.expire_all()

    saved_volunteer = session.get(VolunteerModel, volunteer_id)

    assert saved_volunteer is not None
    assert saved_volunteer.full_name == "Maria Oliveira"
    assert saved_volunteer.is_active is True

    # Creating a volunteer must not create a user account.
    assert session.query(UserModel).count() == initial_user_count


def test_create_volunteer_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    response = client.post(
        "/api/volunteers",
        json={"full_name": "Maria Oliveira"},
    )

    assert response.status_code == 401
    assert session.query(VolunteerModel).count() == 0


def test_volunteer_cannot_create_another_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    response = client.post(
        "/api/volunteers",
        json={"full_name": "Maria Oliveira"},
        headers=headers,
    )

    assert response.status_code == 403
    assert session.query(VolunteerModel).count() == 0


@pytest.mark.parametrize(
    "full_name",
    ["", "   ", "\t", "\n"],
)
def test_create_volunteer_rejects_blank_name(
    api_client: tuple[TestClient, Session],
    full_name: str,
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    response = client.post(
        "/api/volunteers",
        json={"full_name": full_name},
        headers=headers,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == ("Volunteer name cannot be blank")

    assert session.query(VolunteerModel).count() == 0


def test_list_volunteers_returns_empty_list(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    response = client.get(
        "/api/volunteers",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_admin_can_list_volunteers(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="admin",
    )

    volunteer_a = VolunteerModel(
        id=uuid4(),
        full_name="Carlos Santos",
        is_active=True,
    )
    volunteer_b = VolunteerModel(
        id=uuid4(),
        full_name="Ana Oliveira",
        is_active=True,
    )
    volunteer_c = VolunteerModel(
        id=uuid4(),
        full_name="Bruno Silva",
        is_active=False,
    )

    session.add_all([volunteer_a, volunteer_b, volunteer_c])
    session.commit()

    response = client.get(
        "/api/volunteers",
        headers=headers,
    )

    assert response.status_code == 200

    data = response.json()

    assert [item["full_name"] for item in data] == [
        "Ana Oliveira",
        "Bruno Silva",
        "Carlos Santos",
    ]

    assert [item["is_active"] for item in data] == [
        True,
        False,
        True,
    ]

    assert all(set(item.keys()) == {"id", "full_name", "is_active"} for item in data)


def test_volunteer_can_list_volunteers(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    volunteer = VolunteerModel(
        id=uuid4(),
        full_name="Maria Oliveira",
        is_active=True,
    )

    session.add(volunteer)
    session.commit()

    response = client.get(
        "/api/volunteers",
        headers=headers,
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["full_name"] == "Maria Oliveira"


def test_list_volunteers_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    response = client.get("/api/volunteers")

    assert response.status_code == 401
    assert session.query(VolunteerModel).count() == 0


def test_admin_can_update_volunteer_name(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="admin")

    volunteer = VolunteerModel(
        id=uuid4(),
        full_name="Maria Oliveira",
        is_active=True,
    )
    session.add(volunteer)
    session.commit()

    response = client.patch(
        f"/api/volunteers/{volunteer.id}",
        json={"full_name": "Maria Santos"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}

    session.expire_all()
    updated = session.get(VolunteerModel, volunteer.id)

    assert updated is not None
    assert updated.full_name == "Maria Santos"
    assert updated.is_active is True


def test_update_volunteer_strips_name_whitespace(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="admin")

    volunteer = VolunteerModel(
        id=uuid4(),
        full_name="Maria Oliveira",
        is_active=True,
    )
    session.add(volunteer)
    session.commit()

    response = client.patch(
        f"/api/volunteers/{volunteer.id}",
        json={"full_name": "  Maria Santos  "},
        headers=headers,
    )

    assert response.status_code == 200

    session.expire_all()
    updated = session.get(VolunteerModel, volunteer.id)

    assert updated is not None
    assert updated.full_name == "Maria Santos"


@pytest.mark.parametrize(
    "full_name",
    ["", "   ", "\t", "\n", None],
)
def test_update_volunteer_rejects_blank_name(
    api_client: tuple[TestClient, Session],
    full_name: str | None,
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="admin")

    volunteer = VolunteerModel(
        id=uuid4(),
        full_name="Maria Oliveira",
        is_active=True,
    )
    session.add(volunteer)
    session.commit()

    response = client.patch(
        f"/api/volunteers/{volunteer.id}",
        json={"full_name": full_name},
        headers=headers,
    )

    assert response.status_code == 422

    session.expire_all()
    unchanged = session.get(VolunteerModel, volunteer.id)

    assert unchanged is not None
    assert unchanged.full_name == "Maria Oliveira"


def test_update_volunteer_rejects_empty_request(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="admin")

    volunteer = VolunteerModel(
        id=uuid4(),
        full_name="Maria Oliveira",
        is_active=True,
    )
    session.add(volunteer)
    session.commit()

    response = client.patch(
        f"/api/volunteers/{volunteer.id}",
        json={},
        headers=headers,
    )

    assert response.status_code == 422

    session.expire_all()
    unchanged = session.get(VolunteerModel, volunteer.id)

    assert unchanged is not None
    assert unchanged.full_name == "Maria Oliveira"


def test_update_volunteer_returns_404_for_unknown_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="admin")

    response = client.patch(
        f"/api/volunteers/{uuid4()}",
        json={"full_name": "Maria Santos"},
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Volunteer not found"


def test_update_volunteer_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    volunteer = VolunteerModel(
        id=uuid4(),
        full_name="Maria Oliveira",
        is_active=True,
    )
    session.add(volunteer)
    session.commit()

    response = client.patch(
        f"/api/volunteers/{volunteer.id}",
        json={"full_name": "Maria Santos"},
    )

    assert response.status_code == 401

    session.expire_all()
    unchanged = session.get(VolunteerModel, volunteer.id)

    assert unchanged is not None
    assert unchanged.full_name == "Maria Oliveira"


def test_volunteer_cannot_update_another_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(
        session,
        role="volunteer",
    )

    volunteer = VolunteerModel(
        id=uuid4(),
        full_name="Maria Oliveira",
        is_active=True,
    )
    session.add(volunteer)
    session.commit()

    response = client.patch(
        f"/api/volunteers/{volunteer.id}",
        json={"full_name": "Maria Santos"},
        headers=headers,
    )

    assert response.status_code == 403

    session.expire_all()
    unchanged = session.get(VolunteerModel, volunteer.id)

    assert unchanged is not None
    assert unchanged.full_name == "Maria Oliveira"


def test_update_inactive_volunteer_preserves_inactive_status(
    api_client: tuple[TestClient, Session],
) -> None:
    client, session = api_client

    headers = create_authenticated_headers(session, role="admin")

    volunteer = VolunteerModel(
        id=uuid4(),
        full_name="Maria Oliveira",
        is_active=False,
    )
    session.add(volunteer)
    session.commit()

    response = client.patch(
        f"/api/volunteers/{volunteer.id}",
        json={"full_name": "Maria Santos"},
        headers=headers,
    )

    assert response.status_code == 200

    session.expire_all()
    updated = session.get(VolunteerModel, volunteer.id)

    assert updated is not None
    assert updated.full_name == "Maria Santos"
    assert updated.is_active is False


def create_volunteer_assignment_scenario(
    db: Session,
    *,
    volunteer_active: bool = True,
) -> tuple[UUID, UUID, UUID]:
    service_id = uuid4()
    room_id = uuid4()
    session_id = uuid4()
    volunteer_id = uuid4()

    db.add_all(
        [
            ServiceModel(
                id=service_id,
                name="Sunday Service",
                starts_at=datetime.combine(date.today(), time(10, 0)),
                ends_at=None,
            ),
            RoomModel(
                id=room_id,
                name="Sala Infantil",
                is_active=True,
            ),
            VolunteerModel(
                id=volunteer_id,
                full_name="Maria Oliveira",
                is_active=volunteer_active,
            ),
        ]
    )
    db.flush()

    db.add(
        SessionModel(
            id=session_id,
            service_id=service_id,
            room_id=room_id,
            name="Infantil 3-5",
            min_age_years=3,
            max_age_years=5,
            status="scheduled",
        )
    )
    db.commit()

    return service_id, session_id, volunteer_id


def test_assign_volunteer_creates_assignment_via_api(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")
    service_id, session_id, volunteer_id = create_volunteer_assignment_scenario(db)

    response = client.post(
        f"/api/sessions/{session_id}/volunteers",
        headers=headers,
        json={
            "volunteer_id": str(volunteer_id),
            "role": "Teacher",
        },
    )

    assert response.status_code == 201

    assignment_id = UUID(response.json()["assignment_id"])
    assignment = db.get(VolunteerAssignmentModel, assignment_id)

    assert assignment is not None
    assert assignment.service_id == service_id
    assert assignment.session_id == session_id
    assert assignment.volunteer_id == volunteer_id
    assert assignment.role == "Teacher"


def test_assign_volunteer_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    _, session_id, volunteer_id = create_volunteer_assignment_scenario(db)

    response = client.post(
        f"/api/sessions/{session_id}/volunteers",
        json={"volunteer_id": str(volunteer_id)},
    )

    assert response.status_code == 401
    assert db.query(VolunteerAssignmentModel).count() == 0


def test_assign_volunteer_returns_404_for_unknown_session(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")

    response = client.post(
        f"/api/sessions/{uuid4()}/volunteers",
        headers=headers,
        json={"volunteer_id": str(uuid4())},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Session not found"}
    assert db.query(VolunteerAssignmentModel).count() == 0


def test_assign_volunteer_returns_404_for_unknown_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")
    _, session_id, _ = create_volunteer_assignment_scenario(db)

    response = client.post(
        f"/api/sessions/{session_id}/volunteers",
        headers=headers,
        json={"volunteer_id": str(uuid4())},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Volunteer not found"}
    assert db.query(VolunteerAssignmentModel).count() == 0


def test_assign_volunteer_returns_409_for_inactive_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")
    _, session_id, volunteer_id = create_volunteer_assignment_scenario(
        db,
        volunteer_active=False,
    )

    response = client.post(
        f"/api/sessions/{session_id}/volunteers",
        headers=headers,
        json={"volunteer_id": str(volunteer_id)},
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Volunteer is inactive"}
    assert db.query(VolunteerAssignmentModel).count() == 0


def test_assign_volunteer_returns_409_for_duplicate(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")
    _, session_id, volunteer_id = create_volunteer_assignment_scenario(db)

    url = f"/api/sessions/{session_id}/volunteers"
    payload = {"volunteer_id": str(volunteer_id)}

    first_response = client.post(
        url,
        headers=headers,
        json=payload,
    )
    second_response = client.post(
        url,
        headers=headers,
        json=payload,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert second_response.json() == {
        "detail": "Volunteer already assigned to this service"
    }
    assert db.query(VolunteerAssignmentModel).count() == 1


def test_list_service_volunteers_returns_assignments(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")
    service_id, session_id, volunteer_id = create_volunteer_assignment_scenario(db)

    create_response = client.post(
        f"/api/sessions/{session_id}/volunteers",
        headers=headers,
        json={
            "volunteer_id": str(volunteer_id),
            "role": "Teacher",
        },
    )
    assert create_response.status_code == 201

    response = client.get(
        f"/api/services/{service_id}/volunteers",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "assignment_id": create_response.json()["assignment_id"],
            "service_id": str(service_id),
            "session_id": str(session_id),
            "volunteer_id": str(volunteer_id),
            "volunteer_name": "Maria Oliveira",
            "role": "Teacher",
        }
    ]


def test_list_service_volunteers_returns_empty_list(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")
    service_id, _, _ = create_volunteer_assignment_scenario(db)

    response = client.get(
        f"/api/services/{service_id}/volunteers",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_list_service_volunteers_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    service_id, _, _ = create_volunteer_assignment_scenario(db)

    response = client.get(
        f"/api/services/{service_id}/volunteers",
    )

    assert response.status_code == 401


def test_list_service_volunteers_returns_404_for_unknown_service(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")

    response = client.get(
        f"/api/services/{uuid4()}/volunteers",
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Service not found"}


def test_remove_volunteer_assignment_via_api(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")
    _, session_id, volunteer_id = create_volunteer_assignment_scenario(db)

    create_response = client.post(
        f"/api/sessions/{session_id}/volunteers",
        headers=headers,
        json={"volunteer_id": str(volunteer_id)},
    )
    assert create_response.status_code == 201

    assignment_id = UUID(create_response.json()["assignment_id"])

    response = client.delete(
        f"/api/volunteer-assignments/{assignment_id}",
        headers=headers,
    )

    assert response.status_code == 204
    assert response.content == b""
    assert db.get(VolunteerAssignmentModel, assignment_id) is None
    assert db.get(VolunteerModel, volunteer_id) is not None


def test_remove_volunteer_assignment_returns_404_for_unknown_assignment(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")

    response = client.delete(
        f"/api/volunteer-assignments/{uuid4()}",
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Volunteer assignment not found",
    }


def test_remove_volunteer_assignment_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")
    _, session_id, volunteer_id = create_volunteer_assignment_scenario(db)

    create_response = client.post(
        f"/api/sessions/{session_id}/volunteers",
        headers=headers,
        json={"volunteer_id": str(volunteer_id)},
    )
    assert create_response.status_code == 201

    assignment_id = UUID(create_response.json()["assignment_id"])

    response = client.delete(
        f"/api/volunteer-assignments/{assignment_id}",
    )

    assert response.status_code == 401
    assert db.get(VolunteerAssignmentModel, assignment_id) is not None


def test_list_services_generates_todays_recurring_service(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    today = date.today()

    nursery_id = uuid4()
    children_id = uuid4()
    inactive_id = uuid4()

    verification_session.add_all(
        [
            RoomModel(
                id=nursery_id,
                name="Sala 1",
                normalized_name="sala 1",
                is_active=True,
                min_age_years=3,
                max_age_years=5,
            ),
            RoomModel(
                id=children_id,
                name="Sala 2",
                normalized_name="sala 2",
                is_active=True,
                min_age_years=6,
                max_age_years=11,
            ),
            RoomModel(
                id=inactive_id,
                name="Sala desativada",
                normalized_name="sala desativada",
                is_active=False,
                min_age_years=12,
                max_age_years=14,
            ),
        ]
    )

    schedule = RecurringServiceScheduleModel(
        name="Culto Diário",
        frequency="daily",
        start_date=today,
        weekday=None,
        day_of_month=None,
        starts_at=time(18, 0),
        ends_at=time(20, 0),
        is_active=True,
    )

    verification_session.add(schedule)
    verification_session.commit()

    assert verification_session.scalars(select(ServiceModel)).all() == []

    response = client.get(
        "/api/services",
        headers=headers,
        params={"date": today.isoformat()},
    )

    assert response.status_code == 200

    services = response.json()

    assert len(services) == 1
    assert services[0]["name"] == "Culto Diário"
    assert services[0]["starts_at"] == (f"{today.isoformat()}T18:00:00")
    assert services[0]["ends_at"] == (f"{today.isoformat()}T20:00:00")

    persisted_services = verification_session.scalars(select(ServiceModel)).all()

    assert len(persisted_services) == 1

    service = persisted_services[0]

    assert str(service.id) == services[0]["service_id"]
    assert service.recurring_schedule_id == schedule.id

    sessions = verification_session.scalars(
        select(SessionModel).where(SessionModel.service_id == service.id)
    ).all()

    assert len(sessions) == 2

    sessions_by_room = {session.room_id: session for session in sessions}

    nursery_session = sessions_by_room[nursery_id]

    assert nursery_session.name == "Sala 1"
    assert nursery_session.min_age_years == 3
    assert nursery_session.max_age_years == 5

    children_session = sessions_by_room[children_id]

    assert children_session.name == "Sala 2"
    assert children_session.min_age_years == 6
    assert children_session.max_age_years == 11

    assert inactive_id not in sessions_by_room

    original_session_ids = {session.id for session in sessions}

    second_response = client.get(
        "/api/services",
        headers=headers,
        params={"date": today.isoformat()},
    )

    assert second_response.status_code == 200
    assert second_response.json() == services

    assert len(verification_session.scalars(select(ServiceModel)).all()) == 1

    persisted_sessions = verification_session.scalars(
        select(SessionModel).where(SessionModel.service_id == service.id)
    ).all()

    assert len(persisted_sessions) == 2

    assert {session.id for session in persisted_sessions} == original_session_ids


def test_list_services_rejects_recurring_generation_without_room_age_range(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    today = date.today()

    verification_session.add(
        RoomModel(
            id=uuid4(),
            name="Sala sem configuração",
            normalized_name="sala sem configuracao",
            is_active=True,
            min_age_years=None,
            max_age_years=None,
        )
    )

    verification_session.add(
        RecurringServiceScheduleModel(
            name="Culto Diário",
            frequency="daily",
            start_date=today,
            weekday=None,
            day_of_month=None,
            starts_at=time(18, 0),
            ends_at=time(20, 0),
            is_active=True,
        )
    )

    verification_session.commit()

    response = client.get(
        "/api/services",
        headers=headers,
        params={"date": today.isoformat()},
    )

    assert response.status_code == 409
    assert "age range" in response.json()["detail"]

    assert verification_session.scalars(select(ServiceModel)).all() == []

    assert verification_session.scalars(select(SessionModel)).all() == []


def test_list_services_rolls_back_when_recurring_session_creation_fails(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    today = date.today()

    verification_session.add(
        RoomModel(
            id=uuid4(),
            name="Sala 1",
            normalized_name="sala 1",
            is_active=True,
            min_age_years=3,
            max_age_years=5,
        )
    )

    verification_session.add(
        RecurringServiceScheduleModel(
            name="Culto Diário",
            frequency="daily",
            start_date=today,
            weekday=None,
            day_of_month=None,
            starts_at=time(18, 0),
            ends_at=time(20, 0),
            is_active=True,
        )
    )

    verification_session.commit()

    with patch(
        "church_city_kids.api.main.SqlAlchemyCreateServiceRepository.add_session",
        side_effect=RuntimeError("Simulated session persistence failure"),
    ):
        response = client.get(
            "/api/services",
            headers=headers,
            params={"date": today.isoformat()},
        )

    assert response.status_code == 500

    assert verification_session.scalars(select(ServiceModel)).all() == []

    assert verification_session.scalars(select(SessionModel)).all() == []

    # A subsequent request must recover successfully.
    retry_response = client.get(
        "/api/services",
        headers=headers,
        params={"date": today.isoformat()},
    )

    assert retry_response.status_code == 200
    assert len(retry_response.json()) == 1

    assert len(verification_session.scalars(select(ServiceModel)).all()) == 1

    assert len(verification_session.scalars(select(SessionModel)).all()) == 1


@pytest.mark.parametrize(
    ("day_offset", "is_active"),
    [
        (None, True),
        (-1, True),
        (1, True),
        (0, False),
    ],
)
def test_list_services_does_not_generate_unrequested_occurrences(
    api_client: tuple[TestClient, Session],
    day_offset: int | None,
    is_active: bool,
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    today = date.today()

    schedule = RecurringServiceScheduleModel(
        name="Culto Diário",
        frequency="daily",
        start_date=today - timedelta(days=7),
        weekday=None,
        day_of_month=None,
        starts_at=time(18, 0),
        ends_at=time(20, 0),
        is_active=is_active,
    )

    verification_session.add(schedule)
    verification_session.commit()

    params = (
        {}
        if day_offset is None
        else {"date": (today + timedelta(days=day_offset)).isoformat()}
    )

    response = client.get(
        "/api/services",
        headers=headers,
        params=params,
    )

    assert response.status_code == 200
    assert response.json() == []

    assert verification_session.scalars(select(ServiceModel)).all() == []


def test_list_services_preserves_generated_service_after_schedule_update(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    today = date.today()

    schedule = RecurringServiceScheduleModel(
        name="Culto Diário",
        frequency="daily",
        start_date=today,
        weekday=None,
        day_of_month=None,
        starts_at=time(18, 0),
        ends_at=time(20, 0),
        is_active=True,
    )

    verification_session.add(schedule)
    verification_session.commit()

    first_response = client.get(
        "/api/services",
        headers=headers,
        params={"date": today.isoformat()},
    )

    assert first_response.status_code == 200

    original_services = first_response.json()

    assert len(original_services) == 1
    assert original_services[0]["starts_at"] == (f"{today.isoformat()}T18:00:00")

    update_response = client.patch(
        f"/api/admin/recurring-services/{schedule.id}",
        headers=headers,
        json={
            "starts_at": "19:00",
            "ends_at": "21:00",
        },
    )

    assert update_response.status_code == 200
    assert update_response.json()["starts_at"] == "19:00:00"
    assert update_response.json()["ends_at"] == "21:00:00"

    second_response = client.get(
        "/api/services",
        headers=headers,
        params={"date": today.isoformat()},
    )

    assert second_response.status_code == 200
    assert second_response.json() == original_services

    persisted_services = verification_session.scalars(select(ServiceModel)).all()

    assert len(persisted_services) == 1

    service = persisted_services[0]

    assert service.starts_at == datetime.combine(today, time(18, 0))
    assert service.ends_at == datetime.combine(today, time(20, 0))
    assert service.recurring_schedule_id == schedule.id

    verification_session.refresh(schedule)

    assert schedule.starts_at == time(19, 0)
    assert schedule.ends_at == time(21, 0)


def test_list_services_handles_concurrent_recurring_generation(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    today = date.today()
    room_id = uuid4()

    verification_session.add(
        RoomModel(
            id=room_id,
            name="Sala 1",
            normalized_name="sala 1",
            is_active=True,
            min_age_years=3,
            max_age_years=5,
        )
    )

    schedule = RecurringServiceScheduleModel(
        name="Culto Diário",
        frequency="daily",
        start_date=today,
        weekday=None,
        day_of_month=None,
        starts_at=time(18, 0),
        ends_at=time(20, 0),
        is_active=True,
    )

    verification_session.add(schedule)
    verification_session.commit()

    request_count = 5
    barrier = Barrier(request_count)

    def request_services() -> tuple[int, list[dict[str, object]]]:
        barrier.wait(timeout=10)

        response = client.get(
            "/api/services",
            headers=headers,
            params={"date": today.isoformat()},
        )

        return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=request_count) as executor:
        futures = [executor.submit(request_services) for _ in range(request_count)]

        results = [future.result(timeout=30) for future in futures]

    assert all(status_code == 200 for status_code, _ in results)

    expected_services = results[0][1]

    assert len(expected_services) == 1

    assert all(services == expected_services for _, services in results)

    persisted_services = verification_session.scalars(select(ServiceModel)).all()

    assert len(persisted_services) == 1

    service = persisted_services[0]

    assert service.recurring_schedule_id == schedule.id
    assert str(service.id) == expected_services[0]["service_id"]

    persisted_sessions = verification_session.scalars(select(SessionModel)).all()

    assert len(persisted_sessions) == 1
    assert persisted_sessions[0].service_id == service.id
    assert persisted_sessions[0].room_id == room_id


@pytest.mark.parametrize("role", ["admin", "volunteer"])
def test_list_service_pagers_returns_empty_list(
    api_client: tuple[TestClient, Session],
    role: str,
) -> None:
    client, verification_session = api_client

    service_id = create_pager_test_service(verification_session)
    headers = create_authenticated_headers(
        verification_session,
        role=role,
    )

    response = client.get(
        f"/api/services/{service_id}/pagers",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_list_service_pagers_returns_ordered_pagers_with_assignments(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    service_id = create_pager_test_service(verification_session)
    headers = create_authenticated_headers(verification_session)

    family_id = uuid4()
    available_pager_id = uuid4()
    assigned_pager_id = uuid4()
    inactive_pager_id = uuid4()
    released_pager_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )

    verification_session.add_all(
        [
            PagerModel(
                id=released_pager_id,
                code="004",
                is_active=True,
            ),
            PagerModel(
                id=inactive_pager_id,
                code="003",
                is_active=False,
            ),
            PagerModel(
                id=assigned_pager_id,
                code="002",
                is_active=True,
            ),
            PagerModel(
                id=available_pager_id,
                code="001",
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    verification_session.add_all(
        [
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=assigned_pager_id,
                family_id=family_id,
                service_id=service_id,
                assigned_at=datetime(2026, 10, 17, 9, 0),
                released_at=None,
            ),
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=released_pager_id,
                family_id=family_id,
                service_id=service_id,
                assigned_at=datetime(2026, 10, 17, 8, 30),
                released_at=datetime(2026, 10, 17, 8, 45),
            ),
        ]
    )
    verification_session.commit()

    response = client.get(
        f"/api/services/{service_id}/pagers",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(available_pager_id),
            "code": "001",
            "is_active": True,
            "is_available": True,
            "assigned_family_id": None,
        },
        {
            "id": str(assigned_pager_id),
            "code": "002",
            "is_active": True,
            "is_available": False,
            "assigned_family_id": str(family_id),
        },
        {
            "id": str(inactive_pager_id),
            "code": "003",
            "is_active": False,
            "is_available": False,
            "assigned_family_id": None,
        },
        {
            "id": str(released_pager_id),
            "code": "004",
            "is_active": True,
            "is_available": True,
            "assigned_family_id": None,
        },
    ]


def test_list_service_pagers_returns_404_for_missing_service(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(verification_session)

    response = client.get(
        f"/api/services/{uuid4()}/pagers",
        headers=headers,
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Service not found",
    }


def test_list_service_pagers_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    service_id = create_pager_test_service(verification_session)

    response = client.get(
        f"/api/services/{service_id}/pagers",
    )

    assert response.status_code == 401


def test_list_service_pagers_rejects_invalid_service_id(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(verification_session)

    response = client.get(
        "/api/services/invalid-uuid/pagers",
        headers=headers,
    )

    assert response.status_code == 422


def test_list_service_pagers_marks_pager_assigned_to_another_service_unavailable(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    requested_service_id = create_pager_test_service(verification_session)
    other_service_id = create_pager_test_service(verification_session)

    headers = create_authenticated_headers(verification_session)

    family_id = uuid4()
    pager_id = uuid4()
    assignment_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )

    verification_session.add(
        PagerModel(
            id=pager_id,
            code="005",
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        PagerAssignmentModel(
            id=assignment_id,
            pager_id=pager_id,
            family_id=family_id,
            service_id=other_service_id,
            assigned_at=datetime(2026, 10, 17, 9, 0),
            released_at=None,
        )
    )
    verification_session.commit()

    response = client.get(
        f"/api/services/{requested_service_id}/pagers",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(pager_id),
            "code": "005",
            "is_active": True,
            "is_available": False,
            "assigned_family_id": None,
        },
    ]

    assignment = verification_session.get(
        PagerAssignmentModel,
        assignment_id,
    )

    assert assignment is not None
    verification_session.refresh(assignment)

    assert assignment.family_id == family_id
    assert assignment.service_id == other_service_id
    assert assignment.released_at is None


@pytest.mark.parametrize("code", ["1-01", "  1-01  "])
def test_create_pager(
    api_client: tuple[TestClient, Session],
    code: str,
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.post(
        "/api/admin/pagers",
        headers=headers,
        json={"code": code},
    )

    assert response.status_code == 201

    pager_id = UUID(response.json()["pager_id"])
    pager = verification_session.get(PagerModel, pager_id)

    assert pager is not None
    assert pager.code == "1-01"
    assert pager.is_active is True


def test_create_pager_returns_409_for_duplicate_code(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    first_response = client.post(
        "/api/admin/pagers",
        headers=headers,
        json={"code": "1-01"},
    )

    assert first_response.status_code == 201

    duplicate_response = client.post(
        "/api/admin/pagers",
        headers=headers,
        json={"code": "  1-01  "},
    )

    assert duplicate_response.status_code == 409

    pagers = verification_session.query(PagerModel).all()

    assert len(pagers) == 1
    assert pagers[0].code == "1-01"


def test_create_pager_returns_409_for_inactive_duplicate(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    pager_id = uuid4()

    verification_session.add(
        PagerModel(
            id=pager_id,
            code="1-01",
            is_active=False,
        )
    )
    verification_session.commit()

    response = client.post(
        "/api/admin/pagers",
        headers=headers,
        json={"code": "1-01"},
    )

    assert response.status_code == 409

    pagers = verification_session.query(PagerModel).all()

    assert len(pagers) == 1
    assert pagers[0].id == pager_id
    assert pagers[0].is_active is False


@pytest.mark.parametrize(
    "body",
    [
        {"code": ""},
        {"code": "   "},
        {"code": "\t\n"},
        {},
    ],
)
def test_create_pager_rejects_invalid_code(
    api_client: tuple[TestClient, Session],
    body: dict[str, str],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.post(
        "/api/admin/pagers",
        headers=headers,
        json=body,
    )

    assert response.status_code == 422
    assert verification_session.query(PagerModel).count() == 0


def test_create_pager_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    response = client.post(
        "/api/admin/pagers",
        json={"code": "1-01"},
    )

    assert response.status_code == 401
    assert verification_session.query(PagerModel).count() == 0


def test_create_pager_rejects_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.post(
        "/api/admin/pagers",
        headers=headers,
        json={"code": "1-01"},
    )

    assert response.status_code == 403
    assert verification_session.query(PagerModel).count() == 0


def test_create_pager_returns_409_on_database_unique_violation(
    api_client: tuple[TestClient, Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from church_city_kids.infrastructure.persistence.repositories import (
        SqlAlchemyCreatePagerRepository,
    )

    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    pager_id = uuid4()

    verification_session.add(
        PagerModel(
            id=pager_id,
            code="1-01",
            is_active=True,
        )
    )
    verification_session.commit()

    monkeypatch.setattr(
        SqlAlchemyCreatePagerRepository,
        "pager_code_exists",
        lambda self, code: False,
    )

    response = client.post(
        "/api/admin/pagers",
        headers=headers,
        json={"code": "1-01"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Pager code already exists"

    pagers = verification_session.query(PagerModel).all()

    assert len(pagers) == 1
    assert pagers[0].id == pager_id
    assert pagers[0].code == "1-01"
    assert pagers[0].is_active is True


@pytest.mark.parametrize(
    ("initial_status", "requested_status"),
    [
        (True, False),
        (False, True),
        (True, True),
        (False, False),
    ],
)
def test_update_pager_status(
    api_client: tuple[TestClient, Session],
    initial_status: bool,
    requested_status: bool,
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    pager_id = uuid4()

    verification_session.add(
        PagerModel(
            id=pager_id,
            code="1-01",
            is_active=initial_status,
        )
    )
    verification_session.commit()

    response = client.patch(
        f"/api/admin/pagers/{pager_id}",
        headers=headers,
        json={"is_active": requested_status},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "updated"}

    verification_session.expire_all()

    pager = verification_session.get(PagerModel, pager_id)

    assert pager is not None
    assert pager.id == pager_id
    assert pager.code == "1-01"
    assert pager.is_active is requested_status


def test_update_pager_status_returns_404_for_missing_pager(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.patch(
        f"/api/admin/pagers/{uuid4()}",
        headers=headers,
        json={"is_active": False},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Pager not found"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"is_active": None},
        {"is_active": "false"},
        {"is_active": "true"},
        {"is_active": 0},
        {"is_active": 1},
    ],
)
def test_update_pager_status_rejects_invalid_body(
    api_client: tuple[TestClient, Session],
    body: dict[str, object],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    pager_id = uuid4()

    verification_session.add(
        PagerModel(
            id=pager_id,
            code="1-01",
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.patch(
        f"/api/admin/pagers/{pager_id}",
        headers=headers,
        json=body,
    )

    assert response.status_code == 422

    verification_session.expire_all()

    pager = verification_session.get(PagerModel, pager_id)

    assert pager is not None
    assert pager.is_active is True


def test_update_pager_status_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    pager_id = uuid4()

    verification_session.add(
        PagerModel(
            id=pager_id,
            code="1-01",
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.patch(
        f"/api/admin/pagers/{pager_id}",
        json={"is_active": False},
    )

    assert response.status_code == 401

    verification_session.expire_all()

    pager = verification_session.get(PagerModel, pager_id)

    assert pager is not None
    assert pager.is_active is True


def test_update_pager_status_rejects_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    pager_id = uuid4()

    verification_session.add(
        PagerModel(
            id=pager_id,
            code="1-01",
            is_active=True,
        )
    )
    verification_session.commit()

    response = client.patch(
        f"/api/admin/pagers/{pager_id}",
        headers=headers,
        json={"is_active": False},
    )

    assert response.status_code == 403

    verification_session.expire_all()

    pager = verification_session.get(PagerModel, pager_id)

    assert pager is not None
    assert pager.is_active is True


@pytest.mark.parametrize(
    ("released_at", "expected_status"),
    [
        (None, 409),
        (datetime(2026, 10, 17, 11, 0), 200),
    ],
)
def test_update_pager_status_with_assignment(
    api_client: tuple[TestClient, Session],
    released_at: datetime | None,
    expected_status: int,
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    service_id = create_pager_test_service(verification_session)
    family_id = uuid4()
    pager_id = uuid4()
    assignment_id = uuid4()
    assigned_at = datetime(2026, 10, 17, 9, 0)

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )

    verification_session.add(
        PagerModel(
            id=pager_id,
            code="1-01",
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add(
        PagerAssignmentModel(
            id=assignment_id,
            pager_id=pager_id,
            family_id=family_id,
            service_id=service_id,
            assigned_at=assigned_at,
            released_at=released_at,
        )
    )
    verification_session.commit()

    response = client.patch(
        f"/api/admin/pagers/{pager_id}",
        headers=headers,
        json={"is_active": False},
    )

    assert response.status_code == expected_status

    if released_at is None:
        assert response.json()["detail"] == ("Pager has an active assignment")
    else:
        assert response.json() == {"status": "updated"}

    verification_session.expire_all()

    pager = verification_session.get(PagerModel, pager_id)
    assignment = verification_session.get(
        PagerAssignmentModel,
        assignment_id,
    )

    assert pager is not None
    assert pager.id == pager_id
    assert pager.code == "1-01"
    assert pager.is_active is (released_at is None)

    assert assignment is not None
    assert assignment.id == assignment_id
    assert assignment.pager_id == pager_id
    assert assignment.family_id == family_id
    assert assignment.service_id == service_id
    assert assignment.assigned_at == assigned_at
    assert assignment.released_at == released_at


def test_list_pager_inventory_returns_empty_list(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    response = client.get(
        "/api/admin/pagers",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


def test_list_pager_inventory_returns_all_pagers(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    available_pager_id = uuid4()
    assigned_pager_id = uuid4()
    inactive_pager_id = uuid4()
    released_pager_id = uuid4()

    verification_session.add_all(
        [
            PagerModel(
                id=inactive_pager_id,
                code="2-01",
                is_active=False,
            ),
            PagerModel(
                id=assigned_pager_id,
                code="1-02",
                is_active=True,
            ),
            PagerModel(
                id=released_pager_id,
                code="2-02",
                is_active=True,
            ),
            PagerModel(
                id=available_pager_id,
                code="1-01",
                is_active=True,
            ),
        ]
    )
    verification_session.flush()

    service_id = create_pager_test_service(verification_session)
    previous_service_id = create_pager_test_service(verification_session)

    family_id = uuid4()

    verification_session.add(
        FamilyModel(
            id=family_id,
            is_active=True,
        )
    )
    verification_session.flush()

    verification_session.add_all(
        [
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=assigned_pager_id,
                family_id=family_id,
                service_id=service_id,
                assigned_at=datetime(2026, 11, 26, 17, 0),
                released_at=None,
            ),
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=released_pager_id,
                family_id=family_id,
                service_id=previous_service_id,
                assigned_at=datetime(2026, 11, 22, 17, 0),
                released_at=datetime(2026, 11, 22, 18, 0),
            ),
        ]
    )
    verification_session.commit()

    response = client.get(
        "/api/admin/pagers",
        headers=headers,
    )

    assert response.status_code == 200

    assert response.json() == [
        {
            "id": str(available_pager_id),
            "code": "1-01",
            "is_active": True,
            "has_active_assignment": False,
        },
        {
            "id": str(assigned_pager_id),
            "code": "1-02",
            "is_active": True,
            "has_active_assignment": True,
        },
        {
            "id": str(inactive_pager_id),
            "code": "2-01",
            "is_active": False,
            "has_active_assignment": False,
        },
        {
            "id": str(released_pager_id),
            "code": "2-02",
            "is_active": True,
            "has_active_assignment": False,
        },
    ]


def test_list_pager_inventory_requires_authentication(
    api_client: tuple[TestClient, Session],
) -> None:
    client, _ = api_client

    response = client.get("/api/admin/pagers")

    assert response.status_code == 401


def test_list_pager_inventory_rejects_volunteer(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    headers = create_authenticated_headers(
        verification_session,
        role="volunteer",
    )

    response = client.get(
        "/api/admin/pagers",
        headers=headers,
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    ("scenario", "expected_status"),
    [
        ("available", 201),
        ("omitted", 201),
        ("null", 201),
        ("unknown", 404),
        ("inactive", 409),
        ("other_family", 409),
        ("other_service", 409),
        ("other_pager", 409),
        ("existing", 201),
        ("existing_omitted", 201),
        ("released", 201),
        ("closed_session", 409),
        ("invalid_uuid", 422),
        ("required_omitted", 409),
        ("required_null", 409),
        ("required_available", 201),
    ],
)
def test_check_in_pager_assignment(
    api_client: tuple[TestClient, Session],
    scenario: str,
    expected_status: int,
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
        session_status=("closed" if scenario == "closed_session" else "open"),
    )

    child = verification_session.get(ChildModel, child_id)
    session = verification_session.get(SessionModel, session_id)

    assert child is not None
    assert session is not None

    family_id = child.family_id
    service_id = session.service_id

    if scenario.startswith("required_"):
        verification_session.add(
            MinistrySettingsModel(
                id=1,
                pager_required=True,
            )
        )

    pager_id = uuid4()

    if scenario != "unknown":
        verification_session.add(
            PagerModel(
                id=pager_id,
                code="1-01",
                is_active=scenario != "inactive",
            )
        )

    verification_session.commit()

    existing_assignment_id = None

    if scenario in {
        "other_family",
        "other_service",
        "other_pager",
        "existing",
        "existing_omitted",
        "released",
    }:
        assigned_family_id = family_id
        assigned_service_id = service_id
        assigned_pager_id = pager_id

        if scenario == "other_family":
            assigned_family_id = uuid4()
            verification_session.add(
                FamilyModel(
                    id=assigned_family_id,
                    is_active=True,
                )
            )

        if scenario == "other_service":
            assigned_service_id = create_pager_test_service(
                verification_session,
            )

        if scenario == "other_pager":
            assigned_pager_id = uuid4()
            verification_session.add(
                PagerModel(
                    id=assigned_pager_id,
                    code="1-02",
                    is_active=True,
                )
            )

        verification_session.flush()

        existing_assignment_id = uuid4()

        verification_session.add(
            PagerAssignmentModel(
                id=existing_assignment_id,
                pager_id=assigned_pager_id,
                family_id=assigned_family_id,
                service_id=assigned_service_id,
                assigned_at=datetime(2026, 10, 17, 9, 0),
                released_at=(
                    datetime(2026, 10, 17, 9, 30) if scenario == "released" else None
                ),
            )
        )

        verification_session.commit()

    occurred_at = datetime(2026, 10, 17, 10, 0)

    payload = {
        "child_id": str(child_id),
        "session_id": str(session_id),
        "occurred_at": occurred_at.isoformat(),
    }

    if scenario in {"null", "required_null"}:
        payload["pager_id"] = None
    elif scenario == "invalid_uuid":
        payload["pager_id"] = "invalid-uuid"
    elif scenario not in {
        "omitted",
        "existing_omitted",
        "required_omitted",
    }:
        payload["pager_id"] = str(pager_id)

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json=payload,
    )

    assert response.status_code == expected_status, response.text

    verification_session.expire_all()

    attendances = verification_session.scalars(
        select(AttendanceModel).where(
            AttendanceModel.child_id == child_id,
        )
    ).all()

    assignments = verification_session.scalars(select(PagerAssignmentModel)).all()

    if expected_status == 201:
        assert len(attendances) == 1
        assert response.json() == {
            "attendance_id": str(attendances[0].id),
        }
        assert attendances[0].session_id == session_id
        assert attendances[0].checked_in_at == occurred_at
        assert attendances[0].checked_out_at is None
    else:
        assert attendances == []

    new_assignments = [
        assignment
        for assignment in assignments
        if assignment.id != existing_assignment_id
    ]

    if scenario in {"available", "released", "required_available"}:
        assert len(new_assignments) == 1

        assignment = new_assignments[0]

        assert assignment.pager_id == pager_id
        assert assignment.family_id == family_id
        assert assignment.service_id == service_id
        assert assignment.assigned_at == occurred_at
        assert assignment.released_at is None
    else:
        assert new_assignments == []

    if existing_assignment_id is not None:
        existing = verification_session.get(
            PagerAssignmentModel,
            existing_assignment_id,
        )

        assert existing is not None
        assert existing.assigned_at == datetime(2026, 10, 17, 9, 0)
        assert existing.released_at == (
            datetime(2026, 10, 17, 9, 30) if scenario == "released" else None
        )

    expected_details = {
        "required_omitted": "Pager is required",
        "required_null": "Pager is required",
        "unknown": "Pager not found",
        "inactive": "Pager is inactive",
        "other_family": "Pager already assigned",
        "other_service": "Pager already assigned",
        "other_pager": "Pager already assigned",
        "closed_session": "Session is not open",
    }

    if scenario in expected_details:
        assert response.json()["detail"] == expected_details[scenario]


def test_check_in_pager_assignment_rolls_back_on_failure(
    api_client: tuple[TestClient, Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from church_city_kids.infrastructure.persistence.repositories import (
        SqlAlchemyCheckInRepository,
    )

    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    pager_id = uuid4()

    verification_session.add(
        PagerModel(
            id=pager_id,
            code="1-01",
            is_active=True,
        )
    )

    verification_session.commit()

    original_add_attendance = SqlAlchemyCheckInRepository.add_attendance

    def fail_after_flush(self, attendance):
        original_add_attendance(self, attendance)
        self._session.flush()
        raise RuntimeError("Simulated persistence failure")

    monkeypatch.setattr(
        SqlAlchemyCheckInRepository,
        "add_attendance",
        fail_after_flush,
    )

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json={
            "child_id": str(child_id),
            "session_id": str(session_id),
            "occurred_at": "2026-10-17T10:00:00",
            "pager_id": str(pager_id),
        },
    )

    assert response.status_code == 500

    verification_session.expire_all()

    assert verification_session.scalars(select(AttendanceModel)).all() == []

    assert verification_session.scalars(select(PagerAssignmentModel)).all() == []


def create_pager_check_in_sibling(
    session: Session,
    child_id: UUID,
    session_id: UUID,
) -> tuple[UUID, UUID]:
    child = session.get(ChildModel, child_id)
    original_session = session.get(SessionModel, session_id)

    assert child is not None
    assert original_session is not None

    sibling_id = uuid4()
    room_id = uuid4()
    sibling_session_id = uuid4()

    session.add(
        RoomModel(
            id=room_id,
            name="Sala 2",
            normalized_name="sala 2",
            is_active=True,
        )
    )

    session.flush()

    session.add_all(
        [
            ChildModel(
                id=sibling_id,
                family_id=child.family_id,
                full_name="Pedro Silva",
                birth_date=date(2018, 5, 10),
                is_active=True,
            ),
            SessionModel(
                id=sibling_session_id,
                service_id=original_session.service_id,
                room_id=room_id,
                name="Kids 6-11",
                min_age_years=6,
                max_age_years=11,
                status="open",
            ),
        ]
    )

    session.commit()

    return sibling_id, sibling_session_id


def make_pager_check_in_payload(
    child_id: UUID,
    session_id: UUID,
    pager_id: UUID | None,
) -> dict[str, str | None]:
    return {
        "child_id": str(child_id),
        "session_id": str(session_id),
        "occurred_at": "2026-10-17T10:00:00",
        "pager_id": str(pager_id) if pager_id is not None else None,
    }


@pytest.mark.parametrize("pager_required", [True, False])
@pytest.mark.parametrize("select_same_pager", [True, False])
def test_check_in_siblings_share_pager_across_rooms(
    api_client: tuple[TestClient, Session],
    select_same_pager: bool,
    pager_required: bool,
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    sibling_id, sibling_session_id = create_pager_check_in_sibling(
        verification_session,
        child_id,
        session_id,
    )

    pager_id = uuid4()

    verification_session.add(MinistrySettingsModel(id=1, pager_required=pager_required))
    verification_session.add(PagerModel(id=pager_id, code="1-01", is_active=True))
    verification_session.commit()

    first = client.post(
        "/api/check-ins",
        headers=headers,
        json=make_pager_check_in_payload(
            child_id,
            session_id,
            pager_id,
        ),
    )

    second = client.post(
        "/api/check-ins",
        headers=headers,
        json=make_pager_check_in_payload(
            sibling_id,
            sibling_session_id,
            pager_id if select_same_pager else None,
        ),
    )

    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text

    verification_session.expire_all()

    attendances = verification_session.scalars(select(AttendanceModel)).all()

    assignments = verification_session.scalars(select(PagerAssignmentModel)).all()

    assert len(attendances) == 2
    assert {item.child_id for item in attendances} == {
        child_id,
        sibling_id,
    }
    assert {item.session_id for item in attendances} == {
        session_id,
        sibling_session_id,
    }

    assert len(assignments) == 1
    assert assignments[0].pager_id == pager_id
    assert assignments[0].released_at is None

    child = verification_session.get(ChildModel, child_id)
    original_session = verification_session.get(
        SessionModel,
        session_id,
    )

    assert child is not None
    assert original_session is not None
    assert assignments[0].family_id == child.family_id
    assert assignments[0].service_id == original_session.service_id


@pytest.mark.parametrize(
    "scenario",
    [
        "different_families",
        "different_pagers",
        "same_family_same_pager",
    ],
)
def test_concurrent_check_in_pager_assignment(
    api_client: tuple[TestClient, Session],
    scenario: str,
) -> None:
    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    if scenario == "different_families":
        first_child = verification_session.get(ChildModel, child_id)
        assert first_child is not None

        second_family_id = uuid4()
        second_child_id = uuid4()
        second_session_id = session_id

        verification_session.add(FamilyModel(id=second_family_id, is_active=True))
        verification_session.flush()

        verification_session.add(
            ChildModel(
                id=second_child_id,
                family_id=second_family_id,
                full_name="Another Child",
                birth_date=first_child.birth_date,
                is_active=True,
            )
        )
        verification_session.commit()
    else:
        second_child_id, second_session_id = create_pager_check_in_sibling(
            verification_session,
            child_id,
            session_id,
        )

    pager_id = uuid4()
    second_pager_id = pager_id

    verification_session.add(PagerModel(id=pager_id, code="1-01", is_active=True))

    if scenario == "different_pagers":
        second_pager_id = uuid4()
        verification_session.add(
            PagerModel(
                id=second_pager_id,
                code="1-02",
                is_active=True,
            )
        )

    verification_session.commit()

    barrier = Barrier(2)

    def submit(payload: dict[str, str | None]) -> int:
        barrier.wait(timeout=10)
        response = client.post(
            "/api/check-ins",
            headers=headers,
            json=payload,
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            submit,
            make_pager_check_in_payload(
                child_id,
                session_id,
                pager_id,
            ),
        )

        second = executor.submit(
            submit,
            make_pager_check_in_payload(
                second_child_id,
                second_session_id,
                second_pager_id,
            ),
        )

        statuses = sorted([first.result(timeout=20), second.result(timeout=20)])

    if scenario == "same_family_same_pager":
        assert statuses == [201, 201]
        expected_attendances = 2
    else:
        assert statuses == [201, 409]
        expected_attendances = 1

    verification_session.expire_all()

    attendances = verification_session.scalars(select(AttendanceModel)).all()

    assignments = verification_session.scalars(select(PagerAssignmentModel)).all()

    assert len(attendances) == expected_attendances
    assert len(assignments) == 1

    assignment = assignments[0]

    assert assignment.released_at is None

    for attendance in attendances:
        checked_in_child = verification_session.get(
            ChildModel,
            attendance.child_id,
        )
        checked_in_session = verification_session.get(
            SessionModel,
            attendance.session_id,
        )

        assert checked_in_child is not None
        assert checked_in_session is not None
        assert assignment.family_id == checked_in_child.family_id
        assert assignment.service_id == checked_in_session.service_id


def test_concurrent_check_in_and_pager_deactivation(
    api_client: tuple[TestClient, Session],
) -> None:
    client, verification_session = api_client

    volunteer_headers = create_authenticated_headers(
        verification_session,
    )

    admin_headers = create_authenticated_headers(
        verification_session,
        role="admin",
    )

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    pager_id = uuid4()

    verification_session.add(PagerModel(id=pager_id, code="1-01", is_active=True))
    verification_session.commit()

    barrier = Barrier(2)

    def submit_check_in() -> int:
        barrier.wait(timeout=10)

        response = client.post(
            "/api/check-ins",
            headers=volunteer_headers,
            json=make_pager_check_in_payload(
                child_id,
                session_id,
                pager_id,
            ),
        )

        return response.status_code

    def deactivate_pager() -> int:
        barrier.wait(timeout=10)

        response = client.patch(
            f"/api/admin/pagers/{pager_id}",
            headers=admin_headers,
            json={"is_active": False},
        )

        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        check_in_future = executor.submit(submit_check_in)
        deactivate_future = executor.submit(deactivate_pager)

        check_in_status = check_in_future.result(timeout=20)
        deactivate_status = deactivate_future.result(timeout=20)

    assert (check_in_status, deactivate_status) in {
        (201, 409),
        (409, 200),
    }

    verification_session.expire_all()

    pager = verification_session.get(PagerModel, pager_id)
    assert pager is not None

    assignments = verification_session.scalars(select(PagerAssignmentModel)).all()

    attendances = verification_session.scalars(select(AttendanceModel)).all()

    if check_in_status == 201:
        assert pager.is_active
        assert len(assignments) == 1
        assert assignments[0].pager_id == pager_id
        assert assignments[0].released_at is None
        assert len(attendances) == 1
    else:
        assert not pager.is_active
        assert assignments == []
        assert attendances == []


@pytest.mark.parametrize(
    "scenario",
    [
        "single_child",
        "siblings",
        "concurrent_siblings",
        "unauthorized",
        "rollback",
        "before_assignment",
    ],
)
def test_check_out_releases_family_pager(
    api_client: tuple[TestClient, Session],
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
) -> None:
    from church_city_kids.infrastructure.persistence.repositories import (
        SqlAlchemyCheckOutRepository,
    )

    client, verification_session = api_client
    headers = create_authenticated_headers(verification_session)

    child_id, session_id = create_check_in_scenario(
        verification_session,
    )

    guardian_id = create_authorized_guardian(
        verification_session,
        child_id,
    )

    pager_id = uuid4()

    verification_session.add(PagerModel(id=pager_id, code="1-01", is_active=True))
    verification_session.commit()

    response = client.post(
        "/api/check-ins",
        headers=headers,
        json=make_pager_check_in_payload(
            child_id,
            session_id,
            pager_id,
        ),
    )

    assert response.status_code == 201, response.text
    attendance_id = UUID(response.json()["attendance_id"])

    sibling_attendance_id = None
    sibling_guardian_id = None

    if scenario in {"siblings", "concurrent_siblings"}:
        sibling_id, sibling_session_id = create_pager_check_in_sibling(
            verification_session,
            child_id,
            session_id,
        )

        sibling_guardian_id = create_authorized_guardian(
            verification_session,
            sibling_id,
        )

        response = client.post(
            "/api/check-ins",
            headers=headers,
            json=make_pager_check_in_payload(
                sibling_id,
                sibling_session_id,
                pager_id,
            ),
        )

        assert response.status_code == 201, response.text
        sibling_attendance_id = UUID(response.json()["attendance_id"])

    assignment = verification_session.scalar(select(PagerAssignmentModel))
    assert assignment is not None
    assignment_id = assignment.id
    service_id = assignment.service_id

    if scenario == "before_assignment":
        assignment.assigned_at = datetime(2026, 10, 17, 12, 0)
        verification_session.commit()

    if scenario == "rollback":
        original_save = SqlAlchemyCheckOutRepository.save_attendance

        def fail_after_flush(self, attendance):
            original_save(self, attendance)
            self._session.flush()
            raise RuntimeError("Simulated checkout failure")

        monkeypatch.setattr(
            SqlAlchemyCheckOutRepository,
            "save_attendance",
            fail_after_flush,
        )

    def submit_checkout(
        attendance: UUID,
        guardian: UUID,
        occurred_at: str,
    ) -> int:
        response = client.post(
            "/api/check-outs",
            headers=headers,
            json={
                "attendance_id": str(attendance),
                "guardian_id": str(guardian),
                "occurred_at": occurred_at,
            },
        )
        return response.status_code

    if scenario == "concurrent_siblings":
        assert sibling_attendance_id is not None
        assert sibling_guardian_id is not None

        barrier = Barrier(2)

        def concurrent_checkout(
            attendance: UUID,
            guardian: UUID,
        ) -> int:
            barrier.wait(timeout=10)
            return submit_checkout(
                attendance,
                guardian,
                "2026-10-17T11:00:00",
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(
                concurrent_checkout,
                attendance_id,
                guardian_id,
            )
            second = executor.submit(
                concurrent_checkout,
                sibling_attendance_id,
                sibling_guardian_id,
            )

            assert first.result(timeout=20) == 200
            assert second.result(timeout=20) == 200

    else:
        checkout_status = submit_checkout(
            attendance_id,
            uuid4() if scenario == "unauthorized" else guardian_id,
            "2026-10-17T11:00:00",
        )

        expected_status = {
            "unauthorized": 403,
            "rollback": 500,
            "before_assignment": 422,
        }.get(scenario, 200)

        assert checkout_status == expected_status

    verification_session.expire_all()

    assignment = verification_session.get(
        PagerAssignmentModel,
        assignment_id,
    )
    attendance = verification_session.get(
        AttendanceModel,
        attendance_id,
    )

    assert assignment is not None
    assert attendance is not None

    if scenario in {
        "unauthorized",
        "rollback",
        "before_assignment",
    }:
        assert attendance.checked_out_at is None
        assert assignment.released_at is None
        return

    assert attendance.checked_out_at == datetime(
        2026,
        10,
        17,
        11,
        0,
    )

    expected_release = datetime(2026, 10, 17, 11, 0)

    if scenario == "siblings":
        assert assignment.released_at is None
        assert sibling_attendance_id is not None
        assert sibling_guardian_id is not None

        assert (
            submit_checkout(
                sibling_attendance_id,
                sibling_guardian_id,
                "2026-10-17T11:30:00",
            )
            == 200
        )

        expected_release = datetime(2026, 10, 17, 11, 30)

    verification_session.expire_all()

    assignment = verification_session.get(
        PagerAssignmentModel,
        assignment_id,
    )

    assert assignment is not None
    assert assignment.released_at == expected_release
    assert assignment.pager_id == pager_id

    if sibling_attendance_id is not None:
        sibling_attendance = verification_session.get(
            AttendanceModel,
            sibling_attendance_id,
        )
        assert sibling_attendance is not None
        assert sibling_attendance.checked_out_at is not None

    assignments = verification_session.scalars(select(PagerAssignmentModel)).all()

    assert len(assignments) == 1

    response = client.get(
        f"/api/services/{service_id}/pagers",
        headers=headers,
    )

    assert response.status_code == 200

    pager = next(item for item in response.json() if item["id"] == str(pager_id))

    assert pager["is_available"] is True
    assert pager["assigned_family_id"] is None


def test_list_service_attendances_includes_family_pager(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    headers = create_authenticated_headers(db, role="volunteer")

    service_id = uuid4()
    other_service_id = uuid4()
    room_id = uuid4()
    session_id = uuid4()

    family_ids = [uuid4() for _ in range(3)]
    child_ids = [uuid4() for _ in range(4)]
    pager_ids = [uuid4() for _ in range(3)]

    now = datetime(2026, 12, 19, 18, 0)

    db.add_all([FamilyModel(id=family_id, is_active=True) for family_id in family_ids])

    db.add_all(
        [
            ServiceModel(
                id=service_id,
                name="Sunday Service",
                starts_at=now,
                ends_at=None,
            ),
            ServiceModel(
                id=other_service_id,
                name="Other Service",
                starts_at=now,
                ends_at=None,
            ),
            RoomModel(
                id=room_id,
                name="Kids",
                is_active=True,
            ),
        ]
    )
    db.flush()

    db.add(
        SessionModel(
            id=session_id,
            service_id=service_id,
            room_id=room_id,
            name="Kids Session",
            min_age_years=3,
            max_age_years=10,
            status="OPEN",
        )
    )
    db.flush()

    db.add_all(
        [
            ChildModel(
                id=child_id,
                family_id=family_id,
                full_name=f"Child {index}",
                birth_date=date(2020, 1, 1),
                is_active=True,
            )
            for index, (child_id, family_id) in enumerate(
                zip(
                    child_ids,
                    [
                        family_ids[0],
                        family_ids[0],
                        family_ids[1],
                        family_ids[2],
                    ],
                    strict=True,
                ),
                start=1,
            )
        ]
    )

    db.add_all(
        [
            PagerModel(
                id=pager_id,
                code=f"TEST-PAGER-{index}",
                is_active=True,
            )
            for index, pager_id in enumerate(pager_ids, start=1)
        ]
    )
    db.flush()

    db.add_all(
        [
            AttendanceModel(
                id=uuid4(),
                child_id=child_id,
                session_id=session_id,
                checked_in_at=now,
                checked_out_at=None,
                checked_out_by_guardian_id=None,
            )
            for child_id in child_ids
        ]
    )

    db.add_all(
        [
            # Family 0: active pager in current service.
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=pager_ids[0],
                family_id=family_ids[0],
                service_id=service_id,
                assigned_at=now,
                released_at=None,
            ),
            # Family 1: previously released pager.
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=pager_ids[1],
                family_id=family_ids[1],
                service_id=service_id,
                assigned_at=now,
                released_at=now.replace(hour=19),
            ),
            # Family 2: active pager in another service.
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=pager_ids[2],
                family_id=family_ids[2],
                service_id=other_service_id,
                assigned_at=now,
                released_at=None,
            ),
        ]
    )

    db.commit()

    response = client.get(
        f"/api/services/{service_id}/attendances",
        headers=headers,
    )

    assert response.status_code == 200

    pager_by_child = {item["child_id"]: item["pager_code"] for item in response.json()}

    assert len(pager_by_child) == 4

    # Siblings share their family's active pager.
    assert pager_by_child[str(child_ids[0])] == "TEST-PAGER-1"
    assert pager_by_child[str(child_ids[1])] == "TEST-PAGER-1"

    # Released assignments are excluded.
    assert pager_by_child[str(child_ids[2])] is None

    # Assignments from another service are excluded.
    assert pager_by_child[str(child_ids[3])] is None


@pytest.mark.parametrize("role", ["admin", "volunteer"])
def test_previous_service_attendance_regularization(
    api_client: tuple[TestClient, Session],
    role: str,
) -> None:
    from datetime import UTC, timedelta

    client, db = api_client
    headers = create_authenticated_headers(db, role=role)
    child_id, current_session_id = create_check_in_scenario(db)
    child = db.get(ChildModel, child_id)
    current_session = db.get(SessionModel, current_session_id)
    assert child is not None and current_session is not None
    current = db.get(ServiceModel, current_session.service_id)
    assert current is not None

    local_now = datetime.now()
    event_now = datetime.now(UTC).replace(tzinfo=None)
    current.starts_at = local_now
    current.ends_at = local_now + timedelta(hours=2)
    current_session.min_age_years = 0
    current_session.max_age_years = 18
    service_id = current.id
    old_service_id = uuid4()
    old_session_id = uuid4()
    old_attendance_id = uuid4()
    old_sibling_attendance_id = uuid4()
    sibling_id = uuid4()
    pager_id = uuid4()
    assignment_id = uuid4()
    old_time = event_now - timedelta(days=2)
    family_id = child.family_id
    room_id = current_session.room_id

    db.add_all(
        [
            ServiceModel(
                id=old_service_id,
                name="Previous service",
                starts_at=local_now - timedelta(days=2, hours=2),
                ends_at=local_now - timedelta(days=2),
            ),
            ChildModel(
                id=sibling_id,
                family_id=family_id,
                full_name="Sibling",
                birth_date=child.birth_date,
                is_active=True,
            ),
            PagerModel(id=pager_id, code="PENDING-01", is_active=True),
        ]
    )
    db.flush()
    db.add(
        SessionModel(
            id=old_session_id,
            service_id=old_service_id,
            room_id=room_id,
            name="Previous session",
            min_age_years=0,
            max_age_years=18,
            status="open",
        )
    )
    db.flush()
    db.add_all(
        [
            AttendanceModel(
                id=old_attendance_id,
                child_id=child_id,
                session_id=old_session_id,
                checked_in_at=old_time,
            ),
            AttendanceModel(
                id=old_sibling_attendance_id,
                child_id=sibling_id,
                session_id=old_session_id,
                checked_in_at=old_time,
            ),
            PagerAssignmentModel(
                id=assignment_id,
                pager_id=pager_id,
                family_id=family_id,
                service_id=old_service_id,
                assigned_at=old_time,
                released_at=None,
            ),
        ]
    )
    db.commit()

    base_url = f"/api/services/{service_id}"
    pending_url = f"{base_url}/pending-attendances"
    regularize_url = f"{base_url}/regularize-attendances"
    return_url = f"{base_url}/pending-pagers/{assignment_id}/confirm-return"
    close_url = f"/api/sessions/{old_session_id}/close"
    payload = {
        "child_id": str(child_id),
        "session_id": str(current_session_id),
        "occurred_at": datetime.now(UTC).isoformat(),
    }
    assert client.get(pending_url).status_code == 401
    response = client.get(pending_url, headers=headers)
    assert response.status_code == 200, response.text
    report = response.json()
    assert {item["attendance_id"] for item in report["attendances"]} == {
        str(old_attendance_id),
        str(old_sibling_attendance_id),
    }
    assert report["pager_assignments"][0]["can_confirm_return"] is False
    assert client.post(close_url, headers=headers).status_code == 409
    assert (
        client.post(return_url, headers=headers, json={"confirmed": True}).status_code
        == 409
    )
    response = client.post("/api/check-ins", headers=headers, json=payload)
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == {
        "code": "pending_attendance",
        "attendance_ids": [str(old_attendance_id)],
    }

    ids = [str(old_attendance_id), str(old_sibling_attendance_id)]
    assert (
        client.post(
            regularize_url,
            headers=headers,
            json={"attendance_ids": ids, "confirmed": False},
        ).status_code
        == 422
    )
    assert (
        client.post(
            regularize_url,
            headers=headers,
            json={"attendance_ids": [ids[0], str(uuid4())], "confirmed": True},
        ).status_code
        == 409
    )
    db.expire_all()
    old_record = db.get(AttendanceModel, old_attendance_id)
    assert old_record is not None and old_record.regularized_at is None

    # Exercise individual and batch confirmation.
    groups = [[ids[0]], [ids[1]]] if role == "volunteer" else [ids]
    for group in groups:
        response = client.post(
            regularize_url,
            headers=headers,
            json={"attendance_ids": group, "confirmed": True},
        )
        assert response.status_code == 200, response.text

    db.expire_all()
    for attendance_id in (old_attendance_id, old_sibling_attendance_id):
        record = db.get(AttendanceModel, attendance_id)
        assert record is not None
        assert record.checked_out_at is None
        assert record.checked_out_by_guardian_id is None
        assert record.regularized_at is not None
        assert record.regularized_by_user_id is not None
        actor = db.get(UserModel, record.regularized_by_user_id)
        assert actor is not None and actor.role == role
    assignment = db.get(PagerAssignmentModel, assignment_id)
    assert assignment is not None and assignment.released_at is None

    response = client.get(
        f"/api/services/{old_service_id}/attendances", headers=headers
    )
    assert response.status_code == 200 and response.json() == []
    response = client.get(pending_url, headers=headers)
    assert response.status_code == 200 and response.json()["attendances"] == []
    assert response.json()["pager_assignments"][0]["can_confirm_return"] is True
    assert client.post(close_url, headers=headers).status_code == 200

    history = client.get(f"/api/children/{child_id}/attendance", headers=headers)
    assert history.status_code == 200
    assert history.json()[0]["checked_out_at"] is None
    assert history.json()[0]["regularized_at"] is not None

    assert (
        client.post(return_url, headers=headers, json={"confirmed": False}).status_code
        == 422
    )
    response = client.post(return_url, headers=headers, json={"confirmed": True})
    assert response.status_code == 200, response.text
    db.expire_all()
    assert assignment.released_at is not None

    response = client.post("/api/check-ins", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    new_id = response.json()["attendance_id"]
    response = client.post("/api/check-ins", headers=headers, json=payload)
    assert response.status_code == 409
    assert response.json()["detail"] == "Child already checked in"
    response = client.post(
        regularize_url,
        headers=headers,
        json={"attendance_ids": [new_id], "confirmed": True},
    )
    assert response.status_code == 409
    response = client.post(
        regularize_url,
        headers=headers,
        json={"attendance_ids": ids, "confirmed": True},
    )
    assert response.status_code == 409
