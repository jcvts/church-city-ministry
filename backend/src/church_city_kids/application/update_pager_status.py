from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from church_city_kids.domain.pager import Pager


@dataclass(frozen=True)
class UpdatePagerStatusRequest:
    pager_id: UUID
    is_active: bool


class UpdatePagerStatusRepository(Protocol):
    def get_pager(self, pager_id: UUID) -> Pager | None: ...

    def has_active_assignment(self, pager_id: UUID) -> bool: ...

    def save_pager(self, pager: Pager) -> None: ...


class PagerNotFoundError(Exception):
    pass


class PagerHasActiveAssignmentError(Exception):
    pass


def update_pager_status(
    request: UpdatePagerStatusRequest,
    repository: UpdatePagerStatusRepository,
) -> None:
    pager = repository.get_pager(request.pager_id)

    if pager is None:
        raise PagerNotFoundError()

    if pager.is_active == request.is_active:
        return

    if request.is_active:
        pager.activate()
    else:
        if repository.has_active_assignment(pager.id):
            raise PagerHasActiveAssignmentError()

        pager.deactivate()

    repository.save_pager(pager)
