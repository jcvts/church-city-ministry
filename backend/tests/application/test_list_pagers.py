from uuid import UUID, uuid4

import pytest

from church_city_kids.application.list_pagers import (
    PagerResult,
    ServiceNotFoundError,
    list_pagers,
)
from church_city_kids.domain.pager import Pager


class FakeListPagersRepository:
    def __init__(
        self,
        pagers: list[tuple[Pager, UUID | None, bool]],
    ) -> None:
        self.pagers = pagers
        self.requested_service_id: UUID | None = None

    def list_for_service(
        self,
        service_id: UUID,
    ) -> list[tuple[Pager, UUID | None, bool]]:
        self.requested_service_id = service_id
        return self.pagers

    def service_exists(self, service_id: UUID) -> bool:
        return True


def test_list_pagers_returns_empty_list() -> None:
    repository = FakeListPagersRepository([])
    service_id = uuid4()

    result = list_pagers(repository, service_id=service_id)

    assert result == []
    assert repository.requested_service_id == service_id


def test_list_pagers_returns_available_pagers() -> None:
    pager_one = Pager(code="001")
    pager_two = Pager(code="002")

    repository = FakeListPagersRepository(
        [
            (pager_one, None, False),
            (pager_two, None, False),
        ]
    )

    result = list_pagers(repository, service_id=uuid4())

    assert result == [
        PagerResult(
            id=pager_one.id,
            code="001",
            is_active=True,
            is_available=True,
            assigned_family_id=None,
        ),
        PagerResult(
            id=pager_two.id,
            code="002",
            is_active=True,
            is_available=True,
            assigned_family_id=None,
        ),
    ]


def test_list_pagers_identifies_assigned_family() -> None:
    pager = Pager(code="012")
    family_id = uuid4()

    repository = FakeListPagersRepository([(pager, family_id, True)])

    result = list_pagers(repository, service_id=uuid4())

    assert len(result) == 1
    assert result[0].id == pager.id
    assert result[0].code == "012"
    assert result[0].assigned_family_id == family_id
    assert result[0].is_active is True
    assert result[0].is_available is False


def test_list_pagers_includes_inactive_pagers() -> None:
    pager = Pager(code="013")
    pager.deactivate()

    repository = FakeListPagersRepository([(pager, None, False)])

    result = list_pagers(repository, service_id=uuid4())

    assert len(result) == 1
    assert result[0].is_active is False
    assert result[0].is_available is False
    assert result[0].assigned_family_id is None


def test_list_pagers_marks_pager_assigned_to_another_service_unavailable() -> None:
    pager = Pager(code="014")

    repository = FakeListPagersRepository([(pager, None, True)])

    result = list_pagers(repository, service_id=uuid4())

    assert len(result) == 1
    assert result[0].is_active is True
    assert result[0].is_available is False
    assert result[0].assigned_family_id is None


def test_list_pagers_marks_inactive_assigned_pager_unavailable() -> None:
    pager = Pager(code="015")
    pager.deactivate()
    family_id = uuid4()

    repository = FakeListPagersRepository([(pager, family_id, True)])

    result = list_pagers(repository, service_id=uuid4())

    assert len(result) == 1
    assert result[0].is_active is False
    assert result[0].is_available is False
    assert result[0].assigned_family_id == family_id


def test_list_pagers_rejects_nonexistent_service() -> None:
    class MissingServiceRepository(FakeListPagersRepository):
        def service_exists(self, service_id: UUID) -> bool:
            return False

        def list_for_service(
            self,
            service_id: UUID,
        ) -> list[tuple[Pager, UUID | None, bool]]:
            raise AssertionError("Pagers must not be queried for a nonexistent service")

    repository = MissingServiceRepository([])

    with pytest.raises(ServiceNotFoundError):
        list_pagers(
            repository,
            service_id=uuid4(),
        )


def test_list_pagers_accepts_existing_service() -> None:
    pager = Pager(code="001")

    repository = FakeListPagersRepository([(pager, None, False)])

    result = list_pagers(
        repository,
        service_id=uuid4(),
    )

    assert len(result) == 1
    assert result[0].id == pager.id
    assert result[0].code == "001"
    assert result[0].is_active is True
    assert result[0].is_available is True
    assert result[0].assigned_family_id is None
