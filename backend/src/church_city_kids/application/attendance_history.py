"""Read-only attendance history contracts and historical interpretation."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from uuid import UUID

AttendanceStatus = Literal["present", "pending", "checked_out", "regularized"]


@dataclass(frozen=True)
class HistoryFilters:
    start_date: date | None = None
    end_date: date | None = None
    service_id: UUID | None = None
    room_id: UUID | None = None
    limit: int = 100
    offset: int = 0


@dataclass(frozen=True)
class HistoryChild:
    id: UUID
    full_name: str
    birth_date: date
    is_active: bool


@dataclass(frozen=True)
class HistoryService:
    id: UUID
    name: str
    starts_at: datetime
    is_cancelled: bool


@dataclass(frozen=True)
class HistoryRoom:
    id: UUID
    name: str
    is_active: bool


@dataclass(frozen=True)
class HistoryOptions:
    services: list[HistoryService]
    rooms: list[HistoryRoom]


@dataclass(frozen=True)
class AttendanceHistoryItem:
    attendance_id: UUID
    child_id: UUID
    child_name: str
    child_birth_date: date
    child_is_active: bool
    family_id: UUID
    service_id: UUID
    service_name: str
    service_starts_at: datetime
    service_is_cancelled: bool
    session_id: UUID
    room_id: UUID
    room_name: str
    room_is_active: bool
    checked_in_at: datetime
    checked_out_at: datetime | None
    checked_out_by_guardian_id: UUID | None
    checked_out_by_guardian_name: str | None
    regularized_at: datetime | None
    regularized_by_user_id: UUID | None
    regularized_by_username: str | None
    pager_codes: list[str]
    status: AttendanceStatus


@dataclass(frozen=True)
class AttendanceHistoryPage:
    items: list[AttendanceHistoryItem]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class HistoricalPager:
    code: str
    assigned_at: datetime
    released_at: datetime | None


def attendance_status(
    *,
    checked_out_at: datetime | None,
    regularized_at: datetime | None,
    service_starts_at: datetime,
    service_ends_at: datetime | None,
    service_is_cancelled: bool,
    now: datetime,
) -> AttendanceStatus:
    if regularized_at is not None:
        return "regularized"
    if checked_out_at is not None:
        return "checked_out"
    if service_is_cancelled:
        return "pending"
    if service_ends_at is not None:
        return "pending" if service_ends_at <= now else "present"
    return "pending" if service_starts_at.date() < now.date() else "present"


def historical_pager_codes(
    assignments: list[HistoricalPager],
    checked_in_at: datetime,
    recorded_end: datetime,
) -> list[str]:
    """Family/service assignments overlapping the recorded attendance.

    A release at the next arrival or another assignment at checkout does not
    transfer that pager to the adjacent attendance. Equal entry/exit timestamps
    can occur; an assignment active at that instant is still relevant.
    """
    if recorded_end < checked_in_at:
        return []
    codes: list[str] = []
    for assignment in sorted(assignments, key=lambda item: item.assigned_at):
        if assignment.released_at is not None and (
            assignment.released_at <= checked_in_at
            or assignment.released_at <= assignment.assigned_at
        ):
            continue
        if recorded_end == checked_in_at:
            if assignment.assigned_at > checked_in_at:
                continue
        elif assignment.assigned_at >= recorded_end:
            continue
        if assignment.code not in codes:
            codes.append(assignment.code)
    return codes
