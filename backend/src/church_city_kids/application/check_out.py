from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from church_city_kids.domain.attendance import (
    Attendance,
    authorize_guardian_pickup,
    check_out,
)
from church_city_kids.domain.errors import GuardianNotAuthorizedForPickupError
from church_city_kids.domain.pager import PagerAssignment
from church_city_kids.domain.people import Child, ChildGuardian, Guardian


@dataclass(frozen=True)
class CheckOutRequest:
    attendance_id: UUID
    occurred_at: datetime
    guardian_id: UUID


@dataclass(frozen=True)
class CheckOutResult:
    attendance_id: UUID


class CheckOutRepository(Protocol):
    def get_attendance(
        self,
        attendance_id: UUID,
    ) -> Attendance | None: ...

    def save_attendance(
        self,
        attendance: Attendance,
    ) -> None: ...

    def get_child(self, child_id: UUID) -> Child | None: ...

    def get_guardian(self, guardian_id: UUID) -> Guardian | None: ...

    def get_child_guardian(
        self,
        child_id: UUID,
        guardian_id: UUID,
    ) -> ChildGuardian | None: ...

    def get_active_family_pager_assignment(
        self,
        family_id: UUID,
        session_id: UUID,
    ) -> PagerAssignment | None: ...

    def has_other_active_family_attendances(
        self,
        *,
        family_id: UUID,
        service_id: UUID,
        exclude_attendance_id: UUID,
    ) -> bool: ...

    def save_pager_assignment(
        self,
        assignment: PagerAssignment,
    ) -> None: ...


def check_out_child(
    request: CheckOutRequest,
    repository: CheckOutRepository,
) -> CheckOutResult:
    attendance = repository.get_attendance(request.attendance_id)

    if attendance is None:
        raise AttendanceNotFoundError()

    child = repository.get_child(attendance.child_id)
    guardian = repository.get_guardian(request.guardian_id)
    link = repository.get_child_guardian(
        attendance.child_id,
        request.guardian_id,
    )

    if child is None or guardian is None or link is None:
        raise GuardianNotAuthorizedForPickupError()

    authorize_guardian_pickup(
        child=child,
        guardian=guardian,
        link=link,
    )

    check_out(
        attendance=attendance,
        occurred_at=request.occurred_at,
    )

    attendance.checked_out_by_guardian_id = guardian.id

    assignment = repository.get_active_family_pager_assignment(
        child.family_id,
        attendance.session_id,
    )

    if assignment is not None:
        has_other_attendances = repository.has_other_active_family_attendances(
            family_id=child.family_id,
            service_id=assignment.service_id,
            exclude_attendance_id=attendance.id,
        )

        if not has_other_attendances:
            if request.occurred_at < assignment.assigned_at:
                raise CheckOutBeforePagerAssignmentError()

            assignment.release(request.occurred_at)
            repository.save_pager_assignment(assignment)

    repository.save_attendance(attendance)

    return CheckOutResult(attendance_id=attendance.id)


class AttendanceNotFoundError(Exception):
    pass


class CheckOutBeforePagerAssignmentError(Exception):
    pass
