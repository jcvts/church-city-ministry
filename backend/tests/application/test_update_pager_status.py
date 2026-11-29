from uuid import UUID, uuid4

import pytest

from church_city_kids.application.update_pager_status import (
    PagerHasActiveAssignmentError,
    PagerNotFoundError,
    UpdatePagerStatusRequest,
    update_pager_status,
)
from church_city_kids.domain.pager import Pager


class FakeUpdatePagerStatusRepository:
    def __init__(self) -> None:
        self.pagers: dict[UUID, Pager] = {}
        self.assigned_pager_ids: set[UUID] = set()
        self.saved_pagers: list[Pager] = []

    def get_pager(self, pager_id: UUID) -> Pager | None:
        return self.pagers.get(pager_id)

    def has_active_assignment(self, pager_id: UUID) -> bool:
        return pager_id in self.assigned_pager_ids

    def save_pager(self, pager: Pager) -> None:
        self.pagers[pager.id] = pager
        self.saved_pagers.append(pager)


def test_update_pager_status_deactivates_available_pager() -> None:
    repository = FakeUpdatePagerStatusRepository()
    pager = Pager(code="1-01")
    repository.pagers[pager.id] = pager

    update_pager_status(
        UpdatePagerStatusRequest(
            pager_id=pager.id,
            is_active=False,
        ),
        repository,
    )

    assert pager.is_active is False
    assert pager.code == "1-01"
    assert repository.saved_pagers == [pager]


def test_update_pager_status_reactivates_inactive_pager() -> None:
    repository = FakeUpdatePagerStatusRepository()
    pager = Pager(code="1-01", is_active=False)
    repository.pagers[pager.id] = pager

    update_pager_status(
        UpdatePagerStatusRequest(
            pager_id=pager.id,
            is_active=True,
        ),
        repository,
    )

    assert pager.is_active is True
    assert pager.code == "1-01"
    assert repository.saved_pagers == [pager]


def test_update_pager_status_rejects_missing_pager() -> None:
    repository = FakeUpdatePagerStatusRepository()

    with pytest.raises(PagerNotFoundError):
        update_pager_status(
            UpdatePagerStatusRequest(
                pager_id=uuid4(),
                is_active=False,
            ),
            repository,
        )

    assert repository.saved_pagers == []


def test_update_pager_status_rejects_deactivation_of_assigned_pager() -> None:
    repository = FakeUpdatePagerStatusRepository()
    pager = Pager(code="1-01")
    repository.pagers[pager.id] = pager
    repository.assigned_pager_ids.add(pager.id)

    with pytest.raises(PagerHasActiveAssignmentError):
        update_pager_status(
            UpdatePagerStatusRequest(
                pager_id=pager.id,
                is_active=False,
            ),
            repository,
        )

    assert pager.is_active is True
    assert repository.saved_pagers == []


@pytest.mark.parametrize("is_active", [True, False])
def test_update_pager_status_is_idempotent(
    is_active: bool,
) -> None:
    repository = FakeUpdatePagerStatusRepository()
    pager = Pager(code="1-01", is_active=is_active)
    repository.pagers[pager.id] = pager

    update_pager_status(
        UpdatePagerStatusRequest(
            pager_id=pager.id,
            is_active=is_active,
        ),
        repository,
    )

    assert pager.is_active is is_active
    assert repository.saved_pagers == []


def test_update_pager_status_allows_keeping_assigned_pager_active() -> None:
    repository = FakeUpdatePagerStatusRepository()
    pager = Pager(code="1-01")
    repository.pagers[pager.id] = pager
    repository.assigned_pager_ids.add(pager.id)

    update_pager_status(
        UpdatePagerStatusRequest(
            pager_id=pager.id,
            is_active=True,
        ),
        repository,
    )

    assert pager.is_active is True
    assert repository.saved_pagers == []
