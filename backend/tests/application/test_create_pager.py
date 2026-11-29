import pytest

from church_city_kids.application.create_pager import (
    CreatePagerRequest,
    create_pager,
)
from church_city_kids.domain.errors import PagerCodeAlreadyExistsError
from church_city_kids.domain.pager import Pager


class FakeCreatePagerRepository:
    def __init__(self) -> None:
        self.added_pagers: list[Pager] = []

    def add_pager(self, pager: Pager) -> None:
        self.added_pagers.append(pager)

    def pager_code_exists(self, code: str) -> bool:
        return any(pager.code == code for pager in self.added_pagers)


def test_create_pager_creates_active_pager() -> None:
    repository = FakeCreatePagerRepository()

    result = create_pager(
        CreatePagerRequest(code="1-01"),
        repository,
    )

    assert len(repository.added_pagers) == 1

    pager = repository.added_pagers[0]

    assert pager.id == result.pager_id
    assert pager.code == "1-01"
    assert pager.is_active is True


def test_create_pager_strips_surrounding_whitespace() -> None:
    repository = FakeCreatePagerRepository()

    create_pager(
        CreatePagerRequest(code="  2-01  "),
        repository,
    )

    assert len(repository.added_pagers) == 1
    assert repository.added_pagers[0].code == "2-01"


@pytest.mark.parametrize("code", ["", " ", "   ", "\t\n"])
def test_create_pager_rejects_empty_code(code: str) -> None:
    repository = FakeCreatePagerRepository()

    with pytest.raises(ValueError):
        create_pager(
            CreatePagerRequest(code=code),
            repository,
        )

    assert repository.added_pagers == []


def test_create_pager_rejects_duplicate_code() -> None:
    repository = FakeCreatePagerRepository()

    create_pager(
        CreatePagerRequest(code="1-01"),
        repository,
    )

    with pytest.raises(PagerCodeAlreadyExistsError):
        create_pager(
            CreatePagerRequest(code="  1-01  "),
            repository,
        )

    assert len(repository.added_pagers) == 1


def test_create_pager_rejects_duplicate_inactive_pager_code() -> None:
    repository = FakeCreatePagerRepository()

    existing_pager = Pager(code="1-01")
    existing_pager.deactivate()

    repository.add_pager(existing_pager)

    with pytest.raises(PagerCodeAlreadyExistsError):
        create_pager(
            CreatePagerRequest(code="1-01"),
            repository,
        )

    assert len(repository.added_pagers) == 1
    assert existing_pager.is_active is False


def test_create_pager_accepts_same_number_from_different_machines() -> None:
    repository = FakeCreatePagerRepository()

    first = create_pager(
        CreatePagerRequest(code="1-01"),
        repository,
    )

    second = create_pager(
        CreatePagerRequest(code="2-01"),
        repository,
    )

    assert len(repository.added_pagers) == 2
    assert first.pager_id != second.pager_id
