from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from church_city_kids.domain.pager import Pager
from church_city_kids.infrastructure.persistence.base import Base
from church_city_kids.infrastructure.persistence.database import create_sqlite_engine
from church_city_kids.infrastructure.persistence.models import PagerModel
from church_city_kids.infrastructure.persistence.repositories import (
    SqlAlchemyCreatePagerRepository,
)


def test_add_pager_persists_pager(tmp_path: Path) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    pager = Pager(code="1-01")

    try:
        with Session(engine) as session:
            repository = SqlAlchemyCreatePagerRepository(session)

            repository.add_pager(pager)
            session.commit()

        with Session(engine) as session:
            model = session.get(PagerModel, pager.id)

            assert model is not None
            assert model.id == pager.id
            assert model.code == "1-01"
            assert model.is_active is True

    finally:
        engine.dispose()


@pytest.mark.parametrize("is_active", [True, False])
def test_pager_code_exists_detects_existing_pager(
    tmp_path: Path,
    is_active: bool,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            pager = Pager(
                code="1-01",
                is_active=is_active,
            )

            repository = SqlAlchemyCreatePagerRepository(session)

            repository.add_pager(pager)
            session.commit()

            assert repository.pager_code_exists("1-01") is True

    finally:
        engine.dispose()


def test_pager_code_exists_returns_false_for_missing_code(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            repository = SqlAlchemyCreatePagerRepository(session)

            repository.add_pager(Pager(code="1-01"))
            session.commit()

            assert repository.pager_code_exists("1-02") is False

    finally:
        engine.dispose()


def test_add_pagers_with_same_number_from_different_machines(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    first = Pager(code="1-01")
    second = Pager(code="2-01")

    try:
        with Session(engine) as session:
            repository = SqlAlchemyCreatePagerRepository(session)

            repository.add_pager(first)
            repository.add_pager(second)
            session.commit()

        with Session(engine) as session:
            first_model = session.get(PagerModel, first.id)
            second_model = session.get(PagerModel, second.id)

            assert first_model is not None
            assert second_model is not None

            assert first_model.code == "1-01"
            assert second_model.code == "2-01"

    finally:
        engine.dispose()


def test_add_pager_does_not_commit_transaction(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)

    pager = Pager(code="1-01")

    try:
        with Session(engine) as session:
            repository = SqlAlchemyCreatePagerRepository(session)

            repository.add_pager(pager)
            session.flush()
            session.rollback()

        with Session(engine) as session:
            assert session.get(PagerModel, pager.id) is None

    finally:
        engine.dispose()
