from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from church_city_kids.domain.pager import Pager


@dataclass(frozen=True)
class PagerInventoryResult:
    id: UUID
    code: str
    is_active: bool
    has_active_assignment: bool


class ListPagerInventoryRepository(Protocol):
    def list_inventory(self) -> list[tuple[Pager, bool]]: ...


def list_pager_inventory(
    repository: ListPagerInventoryRepository,
) -> list[PagerInventoryResult]:
    return [
        PagerInventoryResult(
            id=pager.id,
            code=pager.code,
            is_active=pager.is_active,
            has_active_assignment=has_active_assignment,
        )
        for pager, has_active_assignment in repository.list_inventory()
    ]
