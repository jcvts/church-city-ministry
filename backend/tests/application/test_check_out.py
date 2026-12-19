from datetime import date, datetime
from uuid import UUID, uuid4

import pytest

from church_city_kids.application.check_out import (
    AttendanceNotFoundError,
    CheckOutBeforePagerAssignmentError,
    CheckOutRequest,
    check_out_child,
)
from church_city_kids.domain.attendance import Attendance
from church_city_kids.domain.errors import (
    AttendanceAlreadyCheckedOutError,
    GuardianNotAuthorizedForPickupError,
)
from church_city_kids.domain.pager import PagerAssignment
from church_city_kids.domain.people import ChildGuardian, Guardian
from tests.domain.factories import make_child, make_family


class FakeCheckOutRepository:
    def __init__(
        self,
        attendance: Attendance,
        *,
        child=None,
        guardian=None,
        link=None,
    ) -> None:
        self.attendance = attendance
        self.child = child
        self.guardian = guardian
        self.link = link
        self.saved_attendances: list[Attendance] = []
        self.pager_assignment: PagerAssignment | None = None
        self.other_active_attendances = False
        self.saved_pager_assignments: list[PagerAssignment] = []

    def get_attendance(
        self,
        attendance_id: UUID,
    ) -> Attendance | None:
        if self.attendance.id == attendance_id:
            return self.attendance
        return None

    def get_child(self, child_id: UUID):
        if self.child is not None and self.child.id == child_id:
            return self.child
        return None

    def get_guardian(self, guardian_id: UUID):
        if self.guardian is not None and self.guardian.id == guardian_id:
            return self.guardian
        return None

    def get_child_guardian(self, child_id: UUID, guardian_id: UUID):
        if (
            self.link is not None
            and self.link.child_id == child_id
            and self.link.guardian_id == guardian_id
        ):
            return self.link
        return None

    def save_attendance(self, attendance: Attendance) -> None:
        self.saved_attendances.append(attendance)

    def get_active_family_pager_assignment(
        self,
        family_id: UUID,
        session_id: UUID,
    ) -> PagerAssignment | None:
        return self.pager_assignment

    def has_other_active_family_attendances(
        self,
        *,
        family_id: UUID,
        service_id: UUID,
        exclude_attendance_id: UUID,
    ) -> bool:
        return self.other_active_attendances

    def save_pager_assignment(
        self,
        assignment: PagerAssignment,
    ) -> None:
        self.saved_pager_assignments.append(assignment)


def test_check_out_child_closes_active_attendance() -> None:
    family = make_family()
    child = make_child(family, birth_date=date(2021, 1, 1))

    guardian = Guardian(
        family_id=family.id,
        full_name="Maria Silva",
    )
    link = ChildGuardian(
        child_id=child.id,
        guardian_id=guardian.id,
        authorized_pickup=True,
    )

    attendance = Attendance(
        child_id=child.id,
        session_id=UUID("00000000-0000-0000-0000-000000000002"),
        checked_in_at=datetime(2026, 10, 4, 18, 30),
    )

    repository = FakeCheckOutRepository(
        attendance,
        child=child,
        guardian=guardian,
        link=link,
    )

    occurred_at = datetime(2026, 10, 4, 20, 0)

    request = CheckOutRequest(
        attendance_id=attendance.id,
        guardian_id=guardian.id,
        occurred_at=occurred_at,
    )

    result = check_out_child(request, repository)

    assert result.attendance_id == attendance.id
    assert attendance.checked_out_at == occurred_at
    assert repository.saved_attendances == [attendance]


def test_check_out_child_rejects_already_checked_out_attendance() -> None:
    family = make_family()
    child = make_child(family, birth_date=date(2021, 1, 1))

    guardian = Guardian(
        family_id=family.id,
        full_name="Maria Silva",
    )
    link = ChildGuardian(
        child_id=child.id,
        guardian_id=guardian.id,
        authorized_pickup=True,
    )

    attendance = Attendance(
        child_id=child.id,
        session_id=UUID("00000000-0000-0000-0000-000000000002"),
        checked_in_at=datetime(2026, 10, 4, 18, 30),
        checked_out_at=datetime(2026, 10, 4, 19, 30),
    )

    repository = FakeCheckOutRepository(
        attendance,
        child=child,
        guardian=guardian,
        link=link,
    )

    request = CheckOutRequest(
        attendance_id=attendance.id,
        guardian_id=guardian.id,
        occurred_at=datetime(2026, 10, 4, 20, 0),
    )

    with pytest.raises(AttendanceAlreadyCheckedOutError):
        check_out_child(request, repository)

    assert attendance.checked_out_at == datetime(2026, 10, 4, 19, 30)
    assert repository.saved_attendances == []


def test_check_out_child_rejects_unknown_attendance() -> None:
    attendance = Attendance(
        child_id=UUID("00000000-0000-0000-0000-000000000001"),
        session_id=UUID("00000000-0000-0000-0000-000000000002"),
        checked_in_at=datetime(2026, 10, 4, 18, 30),
    )

    repository = FakeCheckOutRepository(attendance)

    request = CheckOutRequest(
        attendance_id=UUID("00000000-0000-0000-0000-000000000099"),
        occurred_at=datetime(2026, 10, 4, 20, 0),
        guardian_id=UUID("00000000-0000-0000-0000-000000000003"),
    )

    with pytest.raises(AttendanceNotFoundError):
        check_out_child(request, repository)

    assert repository.saved_attendances == []


def test_check_out_rejects_unauthorized_guardian_without_saving() -> None:
    family = make_family()
    child = make_child(family, birth_date=date(2021, 1, 1))

    guardian = Guardian(
        family_id=family.id,
        full_name="Maria Silva",
    )
    link = ChildGuardian(
        child_id=child.id,
        guardian_id=guardian.id,
        authorized_pickup=False,
    )

    attendance = Attendance(
        child_id=child.id,
        session_id=UUID("00000000-0000-0000-0000-000000000002"),
        checked_in_at=datetime(2026, 10, 4, 18, 30),
    )

    repository = FakeCheckOutRepository(
        attendance,
        child=child,
        guardian=guardian,
        link=link,
    )

    request = CheckOutRequest(
        attendance_id=attendance.id,
        guardian_id=guardian.id,
        occurred_at=datetime(2026, 10, 4, 20, 0),
    )

    with pytest.raises(GuardianNotAuthorizedForPickupError):
        check_out_child(request, repository)

    assert attendance.checked_out_at is None
    assert repository.saved_attendances == []


def test_check_out_allows_authorized_guardian() -> None:
    family = make_family()
    child = make_child(family, birth_date=date(2021, 1, 1))

    guardian = Guardian(
        family_id=family.id,
        full_name="Maria Silva",
    )
    link = ChildGuardian(
        child_id=child.id,
        guardian_id=guardian.id,
        authorized_pickup=True,
    )

    attendance = Attendance(
        child_id=child.id,
        session_id=UUID("00000000-0000-0000-0000-000000000002"),
        checked_in_at=datetime(2026, 10, 4, 18, 30),
    )

    repository = FakeCheckOutRepository(
        attendance,
        child=child,
        guardian=guardian,
        link=link,
    )

    occurred_at = datetime(2026, 10, 4, 20, 0)

    request = CheckOutRequest(
        attendance_id=attendance.id,
        guardian_id=guardian.id,
        occurred_at=occurred_at,
    )

    result = check_out_child(request, repository)

    assert result.attendance_id == attendance.id
    assert attendance.checked_out_at == occurred_at
    assert repository.saved_attendances == [attendance]
    assert attendance.checked_out_by_guardian_id == guardian.id


@pytest.mark.parametrize(
    "scenario",
    [
        "last_child",
        "sibling_present",
        "no_pager",
        "unauthorized",
        "before_assignment",
    ],
)
def test_check_out_pager_release(scenario: str) -> None:
    family = make_family()
    child = make_child(family, birth_date=date(2021, 1, 1))

    guardian = Guardian(
        family_id=family.id,
        full_name="Maria Silva",
    )

    link = ChildGuardian(
        child_id=child.id,
        guardian_id=guardian.id,
        authorized_pickup=scenario != "unauthorized",
    )

    attendance = Attendance(
        child_id=child.id,
        session_id=uuid4(),
        checked_in_at=datetime(2026, 10, 4, 18, 30),
    )

    repository = FakeCheckOutRepository(
        attendance,
        child=child,
        guardian=guardian,
        link=link,
    )

    assignment = PagerAssignment(
        pager_id=uuid4(),
        family_id=family.id,
        service_id=uuid4(),
        assigned_at=datetime(
            2026,
            10,
            4,
            21 if scenario == "before_assignment" else 19,
            0,
        ),
    )

    if scenario != "no_pager":
        repository.pager_assignment = assignment

    repository.other_active_attendances = scenario == "sibling_present"

    occurred_at = datetime(2026, 10, 4, 20, 0)

    request = CheckOutRequest(
        attendance_id=attendance.id,
        guardian_id=guardian.id,
        occurred_at=occurred_at,
    )

    if scenario == "unauthorized":
        with pytest.raises(GuardianNotAuthorizedForPickupError):
            check_out_child(request, repository)

        assert repository.saved_attendances == []
        assert repository.saved_pager_assignments == []
        assert assignment.released_at is None
        return

    if scenario == "before_assignment":
        with pytest.raises(CheckOutBeforePagerAssignmentError):
            check_out_child(request, repository)

        assert repository.saved_attendances == []
        assert repository.saved_pager_assignments == []
        assert assignment.released_at is None
        return

    result = check_out_child(request, repository)

    assert result.attendance_id == attendance.id
    assert repository.saved_attendances == [attendance]

    if scenario == "last_child":
        assert assignment.released_at == occurred_at
        assert repository.saved_pager_assignments == [assignment]
    else:
        assert assignment.released_at is None
        assert repository.saved_pager_assignments == []
