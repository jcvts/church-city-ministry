from datetime import datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.base import Base
from church_city_kids.infrastructure.persistence.database import create_sqlite_engine
from church_city_kids.infrastructure.persistence.models import (
    PagerAssignmentModel,
    PagerModel,
)
from church_city_kids.infrastructure.persistence.repositories import (
    SqlAlchemyListPagersRepository,
)
from tests.integration.persistence.helpers import (
    create_family_and_service,
)


def test_list_pagers_returns_empty_list(tmp_path: Path) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        _, service_id = create_family_and_service(session)

        repository = SqlAlchemyListPagersRepository(session)

        result = repository.list_for_service(service_id)

        assert result == []

    engine.dispose()


def test_list_pagers_returns_all_pagers_ordered_by_code(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        _, service_id = create_family_and_service(session)

        session.add_all(
            [
                PagerModel(id=uuid4(), code="003", is_active=True),
                PagerModel(id=uuid4(), code="001", is_active=True),
                PagerModel(id=uuid4(), code="002", is_active=True),
            ]
        )
        session.commit()

        repository = SqlAlchemyListPagersRepository(session)

        result = repository.list_for_service(service_id)

        assert [pager.code for pager, _, _ in result] == [
            "001",
            "002",
            "003",
        ]
        assert all(family_id is None for _, family_id, _ in result)
        assert all(
            has_active_assignment is False for _, _, has_active_assignment in result
        )

    engine.dispose()


def test_list_pagers_identifies_assigned_family(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        family_id, service_id = create_family_and_service(session)
        pager_id = uuid4()

        session.add(
            PagerModel(
                id=pager_id,
                code="012",
                is_active=True,
            )
        )
        session.flush()

        session.add(
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=pager_id,
                family_id=family_id,
                service_id=service_id,
                assigned_at=datetime(2026, 11, 26, 17, 0),
                released_at=None,
            )
        )
        session.commit()

        repository = SqlAlchemyListPagersRepository(session)

        result = repository.list_for_service(service_id)

        assert len(result) == 1
        pager, assigned_family_id, has_active_assignment = result[0]

        assert pager.code == "012"
        assert pager.id == pager_id
        assert pager.is_active is True
        assert assigned_family_id == family_id
        assert has_active_assignment is True

    engine.dispose()


def test_list_pagers_includes_inactive_pagers(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        _, service_id = create_family_and_service(session)

        session.add(
            PagerModel(
                id=uuid4(),
                code="013",
                is_active=False,
            )
        )
        session.commit()

        repository = SqlAlchemyListPagersRepository(session)

        result = repository.list_for_service(service_id)

        assert len(result) == 1
        pager, family_id, has_active_assignment = result[0]

        assert pager.code == "013"
        assert pager.is_active is False
        assert family_id is None
        assert has_active_assignment is False

    engine.dispose()


def test_list_pagers_ignores_released_assignments(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        family_id, service_id = create_family_and_service(session)
        pager_id = uuid4()

        session.add(
            PagerModel(
                id=pager_id,
                code="014",
                is_active=True,
            )
        )
        session.flush()

        session.add(
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=pager_id,
                family_id=family_id,
                service_id=service_id,
                assigned_at=datetime(2026, 11, 26, 17, 0),
                released_at=datetime(2026, 11, 26, 18, 0),
            )
        )
        session.commit()

        repository = SqlAlchemyListPagersRepository(session)

        result = repository.list_for_service(service_id)

        assert len(result) == 1
        pager, assigned_family_id, has_active_assignment = result[0]

        assert pager.code == "014"
        assert assigned_family_id is None
        assert has_active_assignment is False

    engine.dispose()


def test_list_pagers_detects_active_assignments_from_other_services(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        _, requested_service_id = create_family_and_service(session)
        assigned_family_id, other_service_id = create_family_and_service(session)

        pager_id = uuid4()

        session.add(
            PagerModel(
                id=pager_id,
                code="015",
                is_active=True,
            )
        )
        session.flush()

        session.add(
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=pager_id,
                family_id=assigned_family_id,
                service_id=other_service_id,
                assigned_at=datetime(2026, 11, 26, 17, 0),
                released_at=None,
            )
        )
        session.commit()

        repository = SqlAlchemyListPagersRepository(session)

        result = repository.list_for_service(requested_service_id)

        assert len(result) == 1
        pager, family_id, has_active_assignment = result[0]

        assert pager.code == "015"
        assert pager.is_active is True
        assert family_id is None

        assignment = session.query(PagerAssignmentModel).one()

        assert assignment.service_id == other_service_id
        assert assignment.family_id == assigned_family_id
        assert assignment.released_at is None
        assert has_active_assignment is True

    engine.dispose()


def test_service_exists_returns_true_for_existing_service(tmp_path) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            _, service_id = create_family_and_service(session)
            session.commit()

            repository = SqlAlchemyListPagersRepository(session)

            assert repository.service_exists(service_id) is True
    finally:
        engine.dispose()


def test_service_exists_returns_false_for_missing_service(tmp_path) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            repository = SqlAlchemyListPagersRepository(session)

            assert repository.service_exists(uuid4()) is False
    finally:
        engine.dispose()


def test_list_pagers_does_not_duplicate_pagers_with_assignment_history(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            family_id, service_id = create_family_and_service(session)
            previous_family_id, previous_service_id = create_family_and_service(session)

            pager_id = uuid4()

            session.add(
                PagerModel(
                    id=pager_id,
                    code="016",
                    is_active=True,
                )
            )
            session.flush()

            session.add_all(
                [
                    PagerAssignmentModel(
                        id=uuid4(),
                        pager_id=pager_id,
                        family_id=previous_family_id,
                        service_id=previous_service_id,
                        assigned_at=datetime(2026, 11, 22, 17, 0),
                        released_at=datetime(2026, 11, 22, 18, 0),
                    ),
                    PagerAssignmentModel(
                        id=uuid4(),
                        pager_id=pager_id,
                        family_id=family_id,
                        service_id=service_id,
                        assigned_at=datetime(2026, 11, 26, 15, 0),
                        released_at=datetime(2026, 11, 26, 16, 0),
                    ),
                    PagerAssignmentModel(
                        id=uuid4(),
                        pager_id=pager_id,
                        family_id=family_id,
                        service_id=service_id,
                        assigned_at=datetime(2026, 11, 26, 17, 0),
                        released_at=None,
                    ),
                ]
            )
            session.commit()

            repository = SqlAlchemyListPagersRepository(session)

            result = repository.list_for_service(service_id)

            assert len(result) == 1

            pager, assigned_family_id, has_active_assignment = result[0]

            assert pager.id == pager_id
            assert pager.code == "016"
            assert pager.is_active is True
            assert assigned_family_id == family_id
            assert has_active_assignment is True

            previous_result = repository.list_for_service(previous_service_id)

            assert len(previous_result) == 1

            previous_pager, previous_assignment, is_assigned = previous_result[0]

            assert previous_pager.id == pager_id
            assert previous_assignment is None
            assert is_assigned is True

            assert session.query(PagerAssignmentModel).count() == 3

    finally:
        engine.dispose()
