from church_city_kids.application.list_pager_inventory import (
    PagerInventoryResult,
    list_pager_inventory,
)
from church_city_kids.domain.pager import Pager


class FakeListPagerInventoryRepository:
    def __init__(self) -> None:
        self.pagers: list[tuple[Pager, bool]] = []

    def list_inventory(self) -> list[tuple[Pager, bool]]:
        return self.pagers


def test_list_pager_inventory_returns_empty_list() -> None:
    repository = FakeListPagerInventoryRepository()

    assert list_pager_inventory(repository) == []


def test_list_pager_inventory_returns_available_pager() -> None:
    repository = FakeListPagerInventoryRepository()

    pager = Pager(code="1-01")

    repository.pagers.append((pager, False))

    assert list_pager_inventory(repository) == [
        PagerInventoryResult(
            id=pager.id,
            code="1-01",
            is_active=True,
            has_active_assignment=False,
        )
    ]


def test_list_pager_inventory_returns_assigned_pager() -> None:
    repository = FakeListPagerInventoryRepository()

    pager = Pager(code="1-02")

    repository.pagers.append((pager, True))

    assert list_pager_inventory(repository) == [
        PagerInventoryResult(
            id=pager.id,
            code="1-02",
            is_active=True,
            has_active_assignment=True,
        )
    ]


def test_list_pager_inventory_includes_inactive_pager() -> None:
    repository = FakeListPagerInventoryRepository()

    pager = Pager(
        code="2-01",
        is_active=False,
    )

    repository.pagers.append((pager, False))

    assert list_pager_inventory(repository) == [
        PagerInventoryResult(
            id=pager.id,
            code="2-01",
            is_active=False,
            has_active_assignment=False,
        )
    ]


def test_list_pager_inventory_returns_all_pagers() -> None:
    repository = FakeListPagerInventoryRepository()

    available_pager = Pager(code="1-01")
    assigned_pager = Pager(code="1-02")
    inactive_pager = Pager(
        code="2-01",
        is_active=False,
    )

    repository.pagers.extend(
        [
            (available_pager, False),
            (assigned_pager, True),
            (inactive_pager, False),
        ]
    )

    assert list_pager_inventory(repository) == [
        PagerInventoryResult(
            id=available_pager.id,
            code="1-01",
            is_active=True,
            has_active_assignment=False,
        ),
        PagerInventoryResult(
            id=assigned_pager.id,
            code="1-02",
            is_active=True,
            has_active_assignment=True,
        ),
        PagerInventoryResult(
            id=inactive_pager.id,
            code="2-01",
            is_active=False,
            has_active_assignment=False,
        ),
    ]
