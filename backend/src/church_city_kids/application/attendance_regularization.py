from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


def is_previous_service(
    *,
    starts_at: datetime,
    ends_at: datetime | None,
    current_starts_at: datetime,
    now: datetime,
) -> bool:
    """Schedules use local wall time. Only earlier, non-overlapping services qualify."""
    if starts_at >= current_starts_at:
        return False
    if ends_at is not None:
        return ends_at <= min(current_starts_at, now)
    return starts_at.date() < min(current_starts_at.date(), now.date())


@dataclass(frozen=True)
class PendingAttendance:
    attendance_id: UUID
    child_id: UUID
    child_name: str
    family_id: UUID
    service_id: UUID
    service_name: str
    service_starts_at: datetime
    session_id: UUID
    room_name: str
    checked_in_at: datetime


@dataclass(frozen=True)
class PendingPagerReturn:
    assignment_id: UUID
    pager_id: UUID
    pager_code: str
    family_id: UUID
    service_id: UUID
    service_name: str
    assigned_at: datetime
    can_confirm_return: bool


@dataclass(frozen=True)
class PendingAttendanceReport:
    attendances: list[PendingAttendance]
    pager_assignments: list[PendingPagerReturn]


class ReceptionServiceNotFoundError(Exception):
    pass


class RegularizationConflictError(Exception):
    pass


class RegularizationRepository(Protocol):
    def list_pending(
        self, service_id: UUID, now: datetime
    ) -> PendingAttendanceReport | None: ...

    def regularize_attendances(
        self, attendance_ids: list[UUID], user_id: UUID, occurred_at: datetime
    ) -> None: ...

    def confirm_pager_return(
        self, assignment_id: UUID, occurred_at: datetime
    ) -> None: ...


def get_pending_attendances(
    repository: RegularizationRepository,
    service_id: UUID,
    now: datetime,
) -> PendingAttendanceReport:
    report = repository.list_pending(service_id, now)
    if report is None:
        raise ReceptionServiceNotFoundError()
    return report


def regularize_pending_attendances(
    repository: RegularizationRepository,
    *,
    service_id: UUID,
    attendance_ids: list[UUID],
    user_id: UUID,
    now: datetime,
    occurred_at: datetime,
) -> None:
    report = get_pending_attendances(repository, service_id, now)
    eligible = {
        item.attendance_id
        for item in report.attendances
        if item.checked_in_at <= occurred_at
    }
    if not attendance_ids or not set(attendance_ids) <= eligible:
        raise RegularizationConflictError(
            "Attendance is not pending from a previous service"
        )

    repository.regularize_attendances(attendance_ids, user_id, occurred_at)


def confirm_previous_pager_return(
    repository: RegularizationRepository,
    *,
    service_id: UUID,
    assignment_id: UUID,
    now: datetime,
    occurred_at: datetime,
) -> None:
    report = get_pending_attendances(repository, service_id, now)
    if not any(
        item.assignment_id == assignment_id
        and item.can_confirm_return
        and item.assigned_at <= occurred_at
        for item in report.pager_assignments
    ):
        raise RegularizationConflictError(
            "Pager return cannot be confirmed for this assignment"
        )
    repository.confirm_pager_return(assignment_id, occurred_at)
