from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from church_city_kids.application.update_pager_status import (
    UpdatePagerStatusRequest,
    update_pager_status,
)
from church_city_kids.infrastructure.persistence.base import Base
from church_city_kids.infrastructure.persistence.database import (
    create_sqlite_engine,
)
from church_city_kids.infrastructure.persistence.models import (
    PagerAssignmentModel,
    PagerModel,
)
from church_city_kids.infrastructure.persistence.repositories import (
    SqlAlchemyUpdatePagerStatusRepository,
)
from tests.integration.persistence.helpers import (
    create_family_and_service,
)


@pytest.mark.parametrize("is_active", [True, False])
def test_update_pager_repository_returns_pager(
    tmp_path: Path,
    is_active: bool,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    pager_id = uuid4()

    with Session(engine) as session:
        session.add(
            PagerModel(
                id=pager_id,
                code="1-01",
                is_active=is_active,
            )
        )
        session.commit()

    with Session(engine) as session:
        repository = SqlAlchemyUpdatePagerStatusRepository(session)

        result = repository.get_pager(pager_id)

        assert result is not None
        assert result.id == pager_id
        assert result.code == "1-01"
        assert result.is_active is is_active

    engine.dispose()


def test_update_pager_repository_returns_none_for_missing_pager(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        repository = SqlAlchemyUpdatePagerStatusRepository(session)

        assert repository.get_pager(uuid4()) is None

    engine.dispose()


def test_update_pager_repository_detects_active_assignment(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    pager_id = uuid4()

    with Session(engine) as session:
        family_id, service_id = create_family_and_service(session)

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
                assigned_at=datetime(2026, 11, 22, 9, 0),
                released_at=None,
            )
        )
        session.commit()

    with Session(engine) as session:
        repository = SqlAlchemyUpdatePagerStatusRepository(session)

        assert repository.has_active_assignment(pager_id) is True

    engine.dispose()


def test_update_pager_repository_returns_false_without_assignments(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    pager_id = uuid4()

    with Session(engine) as session:
        session.add(
            PagerModel(
                id=pager_id,
                code="1-01",
                is_active=True,
            )
        )
        session.commit()

    with Session(engine) as session:
        repository = SqlAlchemyUpdatePagerStatusRepository(session)

        assert repository.has_active_assignment(pager_id) is False

    engine.dispose()


def test_update_pager_repository_ignores_released_assignments(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    pager_id = uuid4()
    assignment_id = uuid4()
    assigned_at = datetime(2026, 11, 22, 9, 0)
    released_at = datetime(2026, 11, 22, 11, 0)

    with Session(engine) as session:
        family_id, service_id = create_family_and_service(session)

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
                id=assignment_id,
                pager_id=pager_id,
                family_id=family_id,
                service_id=service_id,
                assigned_at=assigned_at,
                released_at=released_at,
            )
        )
        session.commit()

    with Session(engine) as session:
        repository = SqlAlchemyUpdatePagerStatusRepository(session)

        assert repository.has_active_assignment(pager_id) is False

        update_pager_status(
            UpdatePagerStatusRequest(
                pager_id=pager_id,
                is_active=False,
            ),
            repository,
        )
        session.commit()

    with Session(engine) as session:
        pager = session.get(PagerModel, pager_id)
        assignment = session.get(PagerAssignmentModel, assignment_id)

        assert pager is not None
        assert pager.is_active is False
        assert pager.code == "1-01"

        assert assignment is not None
        assert assignment.pager_id == pager_id
        assert assignment.family_id == family_id
        assert assignment.service_id == service_id
        assert assignment.assigned_at == assigned_at
        assert assignment.released_at == released_at

    engine.dispose()


@pytest.mark.parametrize("initial_status", [True, False])
def test_update_pager_repository_persists_status_change(
    tmp_path: Path,
    initial_status: bool,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    pager_id = uuid4()

    with Session(engine) as session:
        session.add(
            PagerModel(
                id=pager_id,
                code="1-01",
                is_active=initial_status,
            )
        )
        session.commit()

    with Session(engine) as session:
        repository = SqlAlchemyUpdatePagerStatusRepository(session)

        update_pager_status(
            UpdatePagerStatusRequest(
                pager_id=pager_id,
                is_active=not initial_status,
            ),
            repository,
        )
        session.commit()

    with Session(engine) as session:
        pager = session.get(PagerModel, pager_id)

        assert pager is not None
        assert pager.id == pager_id
        assert pager.code == "1-01"
        assert pager.is_active is (not initial_status)

    engine.dispose()


def test_update_pager_repository_does_not_commit_transaction(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    pager_id = uuid4()

    with Session(engine) as session:
        session.add(
            PagerModel(
                id=pager_id,
                code="1-01",
                is_active=True,
            )
        )
        session.commit()

    with Session(engine) as session:
        repository = SqlAlchemyUpdatePagerStatusRepository(session)

        update_pager_status(
            UpdatePagerStatusRequest(
                pager_id=pager_id,
                is_active=False,
            ),
            repository,
        )

        session.flush()
        session.rollback()

    with Session(engine) as session:
        pager = session.get(PagerModel, pager_id)

        assert pager is not None
        assert pager.is_active is True

    engine.dispose()
