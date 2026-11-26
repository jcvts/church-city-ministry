from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session as DbSession

from church_city_kids.domain.scheduling import SessionStatus
from church_city_kids.infrastructure.persistence.database import (
    create_sqlite_engine,
)
from church_city_kids.infrastructure.persistence.models import (
    AttendanceModel,
    Base,
    ChildModel,
    FamilyModel,
    RoomModel,
    ServiceModel,
    SessionModel,
)
from church_city_kids.infrastructure.persistence.repositories import (
    SqlAlchemyManageSessionRepository,
)


def test_get_session_returns_domain_session(tmp_path: Path) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    service_id = uuid4()
    room_id = uuid4()
    session_id = uuid4()

    with DbSession(engine) as db_session:
        db_session.add_all(
            [
                ServiceModel(
                    id=service_id,
                    name="Sunday Service",
                    starts_at=datetime(2026, 11, 29, 18, 0),
                ),
                RoomModel(
                    id=room_id,
                    name="Sala Infantil",
                    is_active=True,
                ),
            ]
        )
        db_session.flush()

        db_session.add(
            SessionModel(
                id=session_id,
                service_id=service_id,
                room_id=room_id,
                name="Sala 1",
                min_age_years=3,
                max_age_years=5,
                status="scheduled",
            )
        )
        db_session.commit()

        repository = SqlAlchemyManageSessionRepository(db_session)

        session = repository.get_session(session_id)

        assert session is not None
        assert session.id == session_id
        assert session.service_id == service_id
        assert session.room_id == room_id
        assert session.name == "Sala 1"
        assert session.min_age_years == 3
        assert session.max_age_years == 5
        assert session.status is SessionStatus.SCHEDULED

    engine.dispose()


def test_get_session_returns_none_when_not_found(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    with DbSession(engine) as db_session:
        repository = SqlAlchemyManageSessionRepository(db_session)

        assert repository.get_session(uuid4()) is None

    engine.dispose()


def test_count_active_attendances_excludes_checked_out_records(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    service_id = uuid4()
    room_id = uuid4()
    session_id = uuid4()
    family_id = uuid4()

    active_child_id = uuid4()
    checked_out_child_id = uuid4()

    with DbSession(engine) as db_session:
        db_session.add_all(
            [
                ServiceModel(
                    id=service_id,
                    name="Sunday Service",
                    starts_at=datetime(2026, 11, 29, 18, 0),
                ),
                RoomModel(
                    id=room_id,
                    name="Sala Infantil",
                    is_active=True,
                ),
                FamilyModel(
                    id=family_id,
                    is_active=True,
                ),
            ]
        )
        db_session.flush()

        db_session.add(
            SessionModel(
                id=session_id,
                service_id=service_id,
                room_id=room_id,
                name="Sala 1",
                min_age_years=3,
                max_age_years=5,
                status="open",
            )
        )

        db_session.add_all(
            [
                ChildModel(
                    id=active_child_id,
                    family_id=family_id,
                    full_name="Child Active",
                    birth_date=date(2021, 1, 1),
                    is_active=True,
                ),
                ChildModel(
                    id=checked_out_child_id,
                    family_id=family_id,
                    full_name="Child Checked Out",
                    birth_date=date(2021, 2, 1),
                    is_active=True,
                ),
            ]
        )
        db_session.flush()

        db_session.add_all(
            [
                AttendanceModel(
                    id=uuid4(),
                    child_id=active_child_id,
                    session_id=session_id,
                    checked_in_at=datetime(2026, 11, 29, 18, 5),
                    checked_out_at=None,
                ),
                AttendanceModel(
                    id=uuid4(),
                    child_id=checked_out_child_id,
                    session_id=session_id,
                    checked_in_at=datetime(2026, 11, 29, 18, 10),
                    checked_out_at=datetime(2026, 11, 29, 19, 0),
                ),
            ]
        )
        db_session.commit()

        repository = SqlAlchemyManageSessionRepository(db_session)

        assert repository.count_active_attendances(session_id) == 1

    engine.dispose()


def test_save_session_persists_status_change(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    service_id = uuid4()
    room_id = uuid4()
    session_id = uuid4()

    with DbSession(engine) as db_session:
        db_session.add_all(
            [
                ServiceModel(
                    id=service_id,
                    name="Sunday Service",
                    starts_at=datetime(2026, 11, 29, 18, 0),
                ),
                RoomModel(
                    id=room_id,
                    name="Sala Infantil",
                    is_active=True,
                ),
            ]
        )
        db_session.flush()

        db_session.add(
            SessionModel(
                id=session_id,
                service_id=service_id,
                room_id=room_id,
                name="Sala 1",
                min_age_years=3,
                max_age_years=5,
                status="scheduled",
            )
        )
        db_session.commit()

        repository = SqlAlchemyManageSessionRepository(db_session)

        session = repository.get_session(session_id)

        assert session is not None

        session.open()
        repository.save_session(session)
        db_session.commit()

        db_session.expire_all()

        persisted = db_session.get(SessionModel, session_id)

        assert persisted is not None
        assert persisted.status == "open"

    engine.dispose()
