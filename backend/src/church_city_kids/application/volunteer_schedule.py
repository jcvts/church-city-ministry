"""Rules and read models for planned and confirmed volunteer work."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

ScheduleRole = Literal["monitor", "reception"]
ScheduleKind = Literal["planned", "actual"]
MAX_PLANNING_DAYS = 62


class InvalidPlanningWindowError(ValueError):
    pass


def dates_to_materialize(
    start_date: date,
    end_date: date,
    today: date,
) -> list[date]:
    days = (end_date - start_date).days + 1
    if not 1 <= days <= MAX_PLANNING_DAYS or end_date == date.max:
        raise InvalidPlanningWindowError("Select a period of 1 to 62 days")
    # Never invent past service occurrences while consulting historical dates.
    return [
        start_date + timedelta(days=offset)
        for offset in range(days)
        if start_date + timedelta(days=offset) >= today
    ]


def can_edit_schedule(
    service_date: date,
    today: date,
    user_role: str,
    kind: ScheduleKind,
) -> bool:
    if kind == "planned":
        return service_date == today or (service_date > today and user_role == "admin")
    # Effective activity must never be recorded in advance. Only an admin
    # can correct participation from a past service.
    return service_date == today or (service_date < today and user_role == "admin")


@dataclass(frozen=True)
class ScheduleService:
    service_id: UUID
    name: str
    starts_at: datetime
    ends_at: datetime | None
    is_recurring: bool


@dataclass(frozen=True)
class ScheduleRoom:
    session_id: UUID
    room_name: str
    status: str


@dataclass(frozen=True)
class ScheduleVolunteer:
    volunteer_id: UUID
    volunteer_name: str
    is_active: bool
    role: ScheduleRole
    session_id: UUID | None
    confirmed_at: datetime | None = None
    confirmed_by_user_id: UUID | None = None


@dataclass(frozen=True)
class VolunteerSchedule:
    service: ScheduleService
    rooms: list[ScheduleRoom]
    planned: list[ScheduleVolunteer]
    actual: list[ScheduleVolunteer]
    can_edit_plan: bool
    can_edit_actual: bool
