from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from church_city_kids.domain.pager import Pager


@dataclass(frozen=True)
class PagerResult:
    id: UUID
    code: str
    is_active: bool
    assigned_family_id: UUID | None


class ServiceNotFoundError(Exception):
    pass


class ListPagersRepository(Protocol):
    def service_exists(self, service_id: UUID) -> bool: ...

    def list_for_service(
        self,
        service_id: UUID,
    ) -> list[tuple[Pager, UUID | None]]: ...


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
            assigned_family_id=family_id,
        )
        for pager, family_id in repository.list_for_service(service_id)
    ]
