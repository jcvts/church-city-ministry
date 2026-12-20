from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from church_city_kids.domain.errors import (
    InvalidAgeRangeError,
    InvalidServiceScheduleError,
    InvalidSessionStatusTransitionError,
    RoomAlreadyAssignedInServiceError,
    RoomInactiveError,
    SessionHasActiveAttendancesError,
    VolunteerAlreadyAssignedInServiceError,
    VolunteerInactiveError,
)
from church_city_kids.domain.people import Volunteer

RECOMMENDED_VOLUNTEERS_PER_SESSION = 2


class SessionStatus(Enum):
    SCHEDULED = "scheduled"
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


@dataclass
class Service:
    name: str
    starts_at: datetime
    id: UUID = field(default_factory=uuid4)
    ends_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.ends_at is not None and self.ends_at <= self.starts_at:
            raise InvalidServiceScheduleError()


@dataclass
class Room:
    name: str
    id: UUID = field(default_factory=uuid4)
    is_active: bool = True
    min_age_years: int | None = None
    max_age_years: int | None = None

    def __post_init__(self) -> None:
        if self.min_age_years is None and self.max_age_years is None:
            return

        if (
            self.min_age_years is None
            or self.max_age_years is None
            or self.min_age_years < 0
            or self.max_age_years < self.min_age_years
        ):
            raise InvalidAgeRangeError()

    def deactivate(self) -> None:
        self.is_active = False


@dataclass
class Session:
    service_id: UUID
    room_id: UUID
    name: str
    min_age_years: int
    max_age_years: int
    id: UUID = field(default_factory=uuid4)
    status: SessionStatus = SessionStatus.SCHEDULED

    def __post_init__(self) -> None:
        if self.min_age_years < 0 or self.max_age_years < 0:
            raise InvalidAgeRangeError()
        if self.min_age_years > self.max_age_years:
            raise InvalidAgeRangeError()

    def open(self) -> None:
        if self.status is not SessionStatus.SCHEDULED:
            raise InvalidSessionStatusTransitionError()

        self.status = SessionStatus.OPEN

    def reopen(self) -> None:
        if self.status is not SessionStatus.CLOSED:
            raise InvalidSessionStatusTransitionError()

        self.status = SessionStatus.OPEN

    def close(self, active_attendances: int) -> None:
        if self.status is not SessionStatus.OPEN:
            raise InvalidSessionStatusTransitionError()

        if active_attendances > 0:
            raise SessionHasActiveAttendancesError()

        self.status = SessionStatus.CLOSED


@dataclass
class VolunteerAssignment:
    service_id: UUID
    session_id: UUID | None
    volunteer_id: UUID
    id: UUID = field(default_factory=uuid4)
    role: str | None = None


def create_session(
    service: Service,
    room: Room,
    name: str,
    min_age_years: int,
    max_age_years: int,
    existing_sessions: list[Session],
    *,
    status: SessionStatus = SessionStatus.SCHEDULED,
) -> Session:
    if not room.is_active:
        raise RoomInactiveError()

    for session in existing_sessions:
        if session.service_id == service.id and session.room_id == room.id:
            raise RoomAlreadyAssignedInServiceError()

    session = Session(
        service_id=service.id,
        room_id=room.id,
        name=name,
        min_age_years=min_age_years,
        max_age_years=max_age_years,
        status=status,
    )

    existing_sessions.append(session)

    return session


def assign_volunteer(
    session: Session,
    volunteer: Volunteer,
    assignments_in_service: list[VolunteerAssignment],
    *,
    role: str | None = None,
) -> VolunteerAssignment:
    if not volunteer.is_active:
        raise VolunteerInactiveError()

    for assignment in assignments_in_service:
        if assignment.volunteer_id == volunteer.id:
            raise VolunteerAlreadyAssignedInServiceError()

    assignment = VolunteerAssignment(
        service_id=session.service_id,
        session_id=session.id,
        volunteer_id=volunteer.id,
        role=role,
    )

    assignments_in_service.append(assignment)

    return assignment


def normalize_room_name(name: str) -> str:
    return " ".join(name.split()).casefold()
