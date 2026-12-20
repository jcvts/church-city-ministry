from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from church_city_kids.domain.errors import (
    SessionHasActiveAttendancesError,
)
from church_city_kids.domain.scheduling import Session


class SessionNotFoundError(Exception):
    pass


class ManageSessionRepository(Protocol):
    def get_session(self, session_id: UUID) -> Session | None: ...

    def count_active_attendances(self, session_id: UUID) -> int: ...

    def save_session(self, session: Session) -> None: ...


@dataclass(frozen=True)
class ManageSessionResult:
    session_id: UUID
    status: str


def open_session(
    session_id: UUID,
    repository: ManageSessionRepository,
) -> ManageSessionResult:
    session = repository.get_session(session_id)

    if session is None:
        raise SessionNotFoundError()

    session.open()
    repository.save_session(session)

    return ManageSessionResult(
        session_id=session.id,
        status=session.status.value,
    )


def reopen_session(
    session_id: UUID,
    repository: ManageSessionRepository,
) -> ManageSessionResult:
    session = repository.get_session(session_id)
    if session is None:
        raise SessionNotFoundError()

    session.reopen()
    repository.save_session(session)

    return ManageSessionResult(session_id=session.id, status=session.status.value)


def close_session(
    session_id: UUID,
    repository: ManageSessionRepository,
) -> ManageSessionResult:
    session = repository.get_session(session_id)

    if session is None:
        raise SessionNotFoundError()

    active_attendances = repository.count_active_attendances(
        session_id,
    )

    if active_attendances > 0:
        raise SessionHasActiveAttendancesError()

    session.close(active_attendances)

    repository.save_session(session)

    return ManageSessionResult(
        session_id=session.id,
        status=session.status.value,
    )
