from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from church_city_kids.domain.pager import Pager


@dataclass(frozen=True)
class PagerResult:
    id: UUID
    code: str
    is_active: bool
    is_available: bool
    assigned_family_id: UUID | None


class ServiceNotFoundError(Exception):
    pass


class ListPagersRepository(Protocol):
    def service_exists(self, service_id: UUID) -> bool: ...

    def list_for_service(
        self,
        service_id: UUID,
    ) -> list[tuple[Pager, UUID | None, bool]]: ...


def list_pagers(
    repository: ListPagersRepository,
    *,
    service_id: UUID,
) -> list[PagerResult]:
    if not repository.service_exists(service_id):
        raise ServiceNotFoundError()

    return [
        PagerResult(
            id=pager.id,
            code=pager.code,
            is_active=pager.is_active,
            is_available=pager.is_active and not has_active_assignment,
            assigned_family_id=family_id,
        )
        for pager, family_id, has_active_assignment in repository.list_for_service(
            service_id
        )
    ]
