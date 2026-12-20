from dataclasses import dataclass, replace
from typing import Protocol
from uuid import UUID

from church_city_kids.application.check_in import (
    CheckInRepository,
    CheckInRequest,
    CheckInResult,
    ChildNotFoundError,
    SessionNotFoundError,
    check_in_child,
)
from church_city_kids.domain.errors import (
    ChildAgeOutOfRangeError,
    SessionNotOpenError,
)
from church_city_kids.domain.scheduling import Room, Session, SessionStatus


class RoomRedirectRepository(CheckInRepository, Protocol):
    def get_sessions_for_service(self, service_id: UUID) -> list[Session]: ...

    def get_room(self, room_id: UUID) -> Room | None: ...

    def save_session(self, session: Session) -> None: ...


@dataclass(frozen=True)
class RoomDestination:
    session_id: UUID
    name: str
    min_age_years: int
    max_age_years: int
    status: str


@dataclass(frozen=True)
class RoomRedirectOptions:
    age: int
    destinations: list[RoomDestination]


class RoomRedirectRequiredError(Exception):
    def __init__(self, options: RoomRedirectOptions) -> None:
        super().__init__("Confirm a check-in destination")
        self.options = options


class RoomRedirectConflictError(Exception):
    pass


def get_room_redirect_options(
    request: CheckInRequest,
    repository: RoomRedirectRepository,
) -> RoomRedirectOptions:
    child = repository.get_child(request.child_id)
    if child is None:
        raise ChildNotFoundError()

    source = repository.get_session(request.session_id)
    if source is None:
        raise SessionNotFoundError()
    if source.status is not SessionStatus.OPEN:
        raise SessionNotOpenError()

    service = repository.get_service(source.service_id)
    assert service is not None
    age = child.age_on(service.starts_at.date())

    if source.min_age_years <= age <= source.max_age_years:
        raise RoomRedirectConflictError("Room redirect is no longer applicable")

    destinations: list[RoomDestination] = []
    for session in repository.get_sessions_for_service(service.id):
        if (
            session.id == source.id
            or session.service_id != service.id
            or session.status not in (SessionStatus.SCHEDULED, SessionStatus.OPEN)
            or not session.min_age_years <= age <= session.max_age_years
        ):
            continue
        room = repository.get_room(session.room_id)
        if room is None or not room.is_active:
            continue
        destinations.append(
            RoomDestination(
                session_id=session.id,
                name=room.name,
                min_age_years=session.min_age_years,
                max_age_years=session.max_age_years,
                status=session.status.value,
            )
        )

    destinations.sort(key=lambda item: (item.name.casefold(), str(item.session_id)))
    return RoomRedirectOptions(age=age, destinations=destinations)


def check_in_with_room_redirect(
    request: CheckInRequest,
    repository: RoomRedirectRepository,
    *,
    suggest_room_redirect: bool = False,
    redirect_session_id: UUID | None = None,
) -> CheckInResult:
    """Run inside the caller's single reception lock and database transaction."""

    if redirect_session_id is None:
        try:
            return check_in_child(request, repository)
        except ChildAgeOutOfRangeError:
            if not suggest_room_redirect:
                raise
            raise RoomRedirectRequiredError(
                get_room_redirect_options(request, repository)
            ) from None

    # A confirmation is checked against current database state, rather than
    # trusting the list of options previously displayed to the volunteer.
    options = get_room_redirect_options(request, repository)
    if not any(item.session_id == redirect_session_id for item in options.destinations):
        raise RoomRedirectRequiredError(options)

    destination = repository.get_session(redirect_session_id)
    if destination is None:
        raise SessionNotFoundError()

    if destination.status is SessionStatus.SCHEDULED:
        destination.open()
        repository.save_session(destination)
    elif destination.status is not SessionStatus.OPEN:
        raise RoomRedirectRequiredError(get_room_redirect_options(request, repository))

    # Reuse all existing checks: age, active family/child, pending attendance,
    # duplicate attendance, mandatory pager and family pager sharing.
    # The API commits only after this succeeds; any failure rolls back opening.
    return check_in_child(
        replace(request, session_id=redirect_session_id),
        repository,
    )
