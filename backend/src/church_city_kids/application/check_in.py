from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from church_city_kids.domain.attendance import Attendance, check_in
from church_city_kids.domain.pager import (
    Pager,
    PagerAssignment,
    assign_pager,
)
from church_city_kids.domain.people import Child, Family
from church_city_kids.domain.scheduling import Service, Session


@dataclass(frozen=True)
class CheckInRequest:
    child_id: UUID
    session_id: UUID
    occurred_at: datetime
    pager_id: UUID | None = None


@dataclass(frozen=True)
class CheckInResult:
    attendance_id: UUID


class PagerRequiredError(Exception):
    pass


class CheckInRepository(Protocol):
    def get_child(self, child_id: UUID) -> Child | None: ...

    def get_family(self, family_id: UUID) -> Family | None: ...

    def get_session(self, session_id: UUID) -> Session | None: ...

    def get_service(self, service_id: UUID) -> Service | None: ...

    def pager_is_required(self) -> bool: ...

    def get_active_attendances(
        self,
        child_id: UUID,
    ) -> list[Attendance]: ...

    def add_attendance(self, attendance: Attendance) -> None: ...

    def get_pager(self, pager_id: UUID) -> Pager | None: ...

    def get_active_pager_assignments(
        self,
        *,
        family_id: UUID,
        service_id: UUID,
        pager_id: UUID,
    ) -> list[PagerAssignment]: ...

    def add_pager_assignment(
        self,
        assignment: PagerAssignment,
    ) -> None: ...


def check_in_child(
    request: CheckInRequest,
    repository: CheckInRepository,
) -> CheckInResult:
    child = repository.get_child(request.child_id)
    if child is None:
        raise ChildNotFoundError()

    family = repository.get_family(child.family_id)
    assert family is not None

    session = repository.get_session(request.session_id)
    if session is None:
        raise SessionNotFoundError()

    service = repository.get_service(session.service_id)
    assert service is not None

    active_attendances = repository.get_active_attendances(child.id)

    attendance = check_in(
        child=child,
        family=family,
        session=session,
        service=service,
        active_attendances=active_attendances,
        occurred_at=request.occurred_at,
    )
    if request.pager_id is None and repository.pager_is_required():
        raise PagerRequiredError()

    if request.pager_id is not None:
        pager = repository.get_pager(request.pager_id)

        if pager is None:
            raise PagerNotFoundError()

        active_assignments = repository.get_active_pager_assignments(
            family_id=family.id,
            service_id=service.id,
            pager_id=pager.id,
        )

        existing_assignment_ids = {assignment.id for assignment in active_assignments}

        assignment = assign_pager(
            family_id=family.id,
            service_id=service.id,
            pager=pager,
            active_assignments=active_assignments,
            occurred_at=request.occurred_at,
        )

        if assignment.id not in existing_assignment_ids:
            repository.add_pager_assignment(assignment)

    repository.add_attendance(attendance)

    return CheckInResult(attendance_id=attendance.id)


class ChildNotFoundError(Exception):
    pass


class SessionNotFoundError(Exception):
    pass


class PagerNotFoundError(Exception):
    pass
