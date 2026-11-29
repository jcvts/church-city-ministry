from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from church_city_kids.domain.errors import PagerCodeAlreadyExistsError
from church_city_kids.domain.pager import Pager


@dataclass(frozen=True)
class CreatePagerRequest:
    code: str


@dataclass(frozen=True)
class CreatePagerResult:
    pager_id: UUID


class CreatePagerRepository(Protocol):
    def pager_code_exists(self, code: str) -> bool: ...

    def add_pager(self, pager: Pager) -> None: ...


def create_pager(
    request: CreatePagerRequest,
    repository: CreatePagerRepository,
) -> CreatePagerResult:
    code = request.code.strip()

    if not code:
        raise ValueError("Pager code cannot be empty")

    if repository.pager_code_exists(code):
        raise PagerCodeAlreadyExistsError()

    pager = Pager(code=code)

    repository.add_pager(pager)

    return CreatePagerResult(pager_id=pager.id)
