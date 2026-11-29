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
    SqlAlchemyListPagerInventoryRepository,
)
from tests.integration.persistence.helpers import (
    create_family_and_service,
)


def test_list_pager_inventory_returns_empty_list(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            repository = SqlAlchemyListPagerInventoryRepository(session)

            assert repository.list_inventory() == []
    finally:
        engine.dispose()


def test_list_pager_inventory_returns_all_pagers_ordered_by_code(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            session.add_all(
                [
                    PagerModel(
                        id=uuid4(),
                        code="2-01",
                        is_active=True,
                    ),
                    PagerModel(
                        id=uuid4(),
                        code="1-02",
                        is_active=True,
                    ),
                    PagerModel(
                        id=uuid4(),
                        code="1-01",
                        is_active=True,
                    ),
                ]
            )
            session.commit()

            repository = SqlAlchemyListPagerInventoryRepository(session)

            result = repository.list_inventory()

            assert [pager.code for pager, _ in result] == [
                "1-01",
                "1-02",
                "2-01",
            ]

            assert all(
                has_active_assignment is False for _, has_active_assignment in result
            )
    finally:
        engine.dispose()


def test_list_pager_inventory_includes_inactive_pagers(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            pager_id = uuid4()

            session.add(
                PagerModel(
                    id=pager_id,
                    code="1-01",
                    is_active=False,
                )
            )
            session.commit()

            repository = SqlAlchemyListPagerInventoryRepository(session)

            result = repository.list_inventory()

            assert len(result) == 1

            pager, has_active_assignment = result[0]

            assert pager.id == pager_id
            assert pager.code == "1-01"
            assert pager.is_active is False
            assert has_active_assignment is False
    finally:
        engine.dispose()


def test_list_pager_inventory_identifies_active_assignment(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            family_id, service_id = create_family_and_service(session)
            pager_id = uuid4()

            session.add(
                PagerModel(
                    id=pager_id,
                    code="1-01",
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

            repository = SqlAlchemyListPagerInventoryRepository(session)

            result = repository.list_inventory()

            assert len(result) == 1

            pager, has_active_assignment = result[0]

            assert pager.id == pager_id
            assert pager.code == "1-01"
            assert pager.is_active is True
            assert has_active_assignment is True
    finally:
        engine.dispose()


def test_list_pager_inventory_ignores_released_assignments(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            family_id, service_id = create_family_and_service(session)
            pager_id = uuid4()

            session.add(
                PagerModel(
                    id=pager_id,
                    code="1-01",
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

            repository = SqlAlchemyListPagerInventoryRepository(session)

            result = repository.list_inventory()

            assert len(result) == 1

            pager, has_active_assignment = result[0]

            assert pager.id == pager_id
            assert pager.is_active is True
            assert has_active_assignment is False

            assert session.query(PagerAssignmentModel).count() == 1
    finally:
        engine.dispose()


def test_list_pager_inventory_detects_assignments_across_services(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            first_family_id, first_service_id = create_family_and_service(session)
            second_family_id, second_service_id = create_family_and_service(session)

            first_pager_id = uuid4()
            second_pager_id = uuid4()
            available_pager_id = uuid4()

            session.add_all(
                [
                    PagerModel(
                        id=first_pager_id,
                        code="1-01",
                        is_active=True,
                    ),
                    PagerModel(
                        id=second_pager_id,
                        code="1-02",
                        is_active=True,
                    ),
                    PagerModel(
                        id=available_pager_id,
                        code="2-01",
                        is_active=True,
                    ),
                ]
            )
            session.flush()

            session.add_all(
                [
                    PagerAssignmentModel(
                        id=uuid4(),
                        pager_id=first_pager_id,
                        family_id=first_family_id,
                        service_id=first_service_id,
                        assigned_at=datetime(2026, 11, 22, 17, 0),
                        released_at=None,
                    ),
                    PagerAssignmentModel(
                        id=uuid4(),
                        pager_id=second_pager_id,
                        family_id=second_family_id,
                        service_id=second_service_id,
                        assigned_at=datetime(2026, 11, 26, 17, 0),
                        released_at=None,
                    ),
                ]
            )
            session.commit()

            repository = SqlAlchemyListPagerInventoryRepository(session)

            result = repository.list_inventory()

            assert len(result) == 3

            assert [
                (pager.id, has_active_assignment)
                for pager, has_active_assignment in result
            ] == [
                (first_pager_id, True),
                (second_pager_id, True),
                (available_pager_id, False),
            ]
    finally:
        engine.dispose()


def test_list_pager_inventory_does_not_duplicate_assignment_history(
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
                    code="1-01",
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

            repository = SqlAlchemyListPagerInventoryRepository(session)

            result = repository.list_inventory()

            assert len(result) == 1

            pager, has_active_assignment = result[0]

            assert pager.id == pager_id
            assert pager.code == "1-01"
            assert pager.is_active is True
            assert has_active_assignment is True

            assert session.query(PagerAssignmentModel).count() == 3
    finally:
        engine.dispose()
