from datetime import datetime
from uuid import UUID, uuid4

import pytest

from church_city_kids.application.check_in import (
    CheckInRequest,
    ChildNotFoundError,
    PagerNotFoundError,
    SessionNotFoundError,
    check_in_child,
)
from church_city_kids.domain.attendance import Attendance
from church_city_kids.domain.errors import (
    ChildAlreadyCheckedInError,
    PagerAlreadyAssignedError,
    PagerInactiveError,
)
from church_city_kids.domain.pager import Pager, PagerAssignment
from church_city_kids.domain.people import Child, Family
from church_city_kids.domain.scheduling import (
    Service,
    Session,
    SessionStatus,
)


class FakeCheckInRepository:
    def __init__(
        self,
        *,
        child: Child,
        family: Family,
        session: Session,
        service: Service,
    ) -> None:
        self.child = child
        self.family = family
        self.session = session
        self.service = service
        self.active_attendances: list[Attendance] = []
        self.added_attendances: list[Attendance] = []
        self.pagers: dict[UUID, Pager] = {}
        self.pager_assignments: list[PagerAssignment] = []
        self.added_pager_assignments: list[PagerAssignment] = []
        self.require_pager = False

    def pager_is_required(self) -> bool:
        return self.require_pager

    def get_child(self, child_id: UUID) -> Child | None:
        return self.child if self.child.id == child_id else None

    def get_family(self, family_id: UUID) -> Family | None:
        return self.family if self.family.id == family_id else None

    def get_session(self, session_id: UUID) -> Session | None:
        return self.session if self.session.id == session_id else None

    def get_service(self, service_id: UUID) -> Service | None:
        return self.service if self.service.id == service_id else None

    def get_active_attendances(
        self,
        child_id: UUID,
    ) -> list[Attendance]:
        return [
            attendance
            for attendance in self.active_attendances
            if attendance.child_id == child_id
        ]

    def add_attendance(self, attendance: Attendance) -> None:
        self.added_attendances.append(attendance)

    def get_pager(self, pager_id: UUID) -> Pager | None:
        return self.pagers.get(pager_id)

    def get_active_pager_assignments(
        self,
        *,
        family_id: UUID,
        service_id: UUID,
        pager_id: UUID | None = None,
    ) -> list[PagerAssignment]:
        return [
            assignment
            for assignment in self.pager_assignments
            if assignment.is_active
            and (
                assignment.pager_id == pager_id
                or (
                    assignment.family_id == family_id
                    and assignment.service_id == service_id
                )
            )
        ]

    def add_pager_assignment(
        self,
        assignment: PagerAssignment,
    ) -> None:
        self.added_pager_assignments.append(assignment)
        self.pager_assignments.append(assignment)


def test_check_in_child_creates_attendance() -> None:
    service = Service(
        name="Sunday Service",
        starts_at=datetime(2026, 10, 4, 19, 0),
    )

    family = Family()

    child = Child(
        family_id=family.id,
        full_name="Test Child",
        birth_date=datetime(2021, 1, 1).date(),
    )

    session = Session(
        service_id=service.id,
        room_id=UUID("00000000-0000-0000-0000-000000000001"),
        name="Kids 3-5",
        min_age_years=3,
        max_age_years=5,
        status=SessionStatus.OPEN,
    )

    repository = FakeCheckInRepository(
        child=child,
        family=family,
        session=session,
        service=service,
    )

    occurred_at = datetime(2026, 10, 4, 18, 50)

    request = CheckInRequest(
        child_id=child.id,
        session_id=session.id,
        occurred_at=occurred_at,
    )

    result = check_in_child(request, repository)

    assert len(repository.added_attendances) == 1

    attendance = repository.added_attendances[0]

    assert attendance.id == result.attendance_id
    assert attendance.child_id == child.id
    assert attendance.session_id == session.id
    assert attendance.checked_in_at == occurred_at
    assert attendance.checked_out_at is None


def test_check_in_child_rejects_child_with_active_attendance() -> None:
    service = Service(
        name="Sunday Service",
        starts_at=datetime(2026, 10, 4, 19, 0),
    )

    family = Family()

    child = Child(
        family_id=family.id,
        full_name="Test Child",
        birth_date=datetime(2021, 1, 1).date(),
    )

    session = Session(
        service_id=service.id,
        room_id=UUID("00000000-0000-0000-0000-000000000001"),
        name="Kids 3-5",
        min_age_years=3,
        max_age_years=5,
        status=SessionStatus.OPEN,
    )

    repository = FakeCheckInRepository(
        child=child,
        family=family,
        session=session,
        service=service,
    )

    existing_attendance = Attendance(
        child_id=child.id,
        session_id=session.id,
        checked_in_at=datetime(2026, 10, 4, 18, 30),
    )
    repository.active_attendances.append(existing_attendance)

    request = CheckInRequest(
        child_id=child.id,
        session_id=session.id,
        occurred_at=datetime(2026, 10, 4, 18, 50),
    )

    with pytest.raises(ChildAlreadyCheckedInError):
        check_in_child(request, repository)

    assert repository.added_attendances == []


def test_check_in_child_rejects_unknown_child() -> None:
    service = Service(
        name="Sunday Service",
        starts_at=datetime(2026, 10, 4, 19, 0),
    )

    family = Family()

    child = Child(
        family_id=family.id,
        full_name="Test Child",
        birth_date=datetime(2021, 1, 1).date(),
    )

    session = Session(
        service_id=service.id,
        room_id=UUID("00000000-0000-0000-0000-000000000001"),
        name="Kids 3-5",
        min_age_years=3,
        max_age_years=5,
        status=SessionStatus.OPEN,
    )

    repository = FakeCheckInRepository(
        child=child,
        family=family,
        session=session,
        service=service,
    )

    request = CheckInRequest(
        child_id=UUID("00000000-0000-0000-0000-000000000099"),
        session_id=session.id,
        occurred_at=datetime(2026, 10, 4, 18, 50),
    )

    with pytest.raises(ChildNotFoundError):
        check_in_child(request, repository)

    assert repository.added_attendances == []


def test_check_in_child_rejects_unknown_session() -> None:
    service = Service(
        name="Sunday Service",
        starts_at=datetime(2026, 10, 4, 19, 0),
    )

    family = Family()

    child = Child(
        family_id=family.id,
        full_name="Test Child",
        birth_date=datetime(2021, 1, 1).date(),
    )

    session = Session(
        service_id=service.id,
        room_id=UUID("00000000-0000-0000-0000-000000000001"),
        name="Kids 3-5",
        min_age_years=3,
        max_age_years=5,
        status=SessionStatus.OPEN,
    )

    repository = FakeCheckInRepository(
        child=child,
        family=family,
        session=session,
        service=service,
    )

    request = CheckInRequest(
        child_id=child.id,
        session_id=UUID("00000000-0000-0000-0000-000000000099"),
        occurred_at=datetime(2026, 10, 4, 18, 50),
    )

    with pytest.raises(SessionNotFoundError):
        check_in_child(request, repository)

    assert repository.added_attendances == []


@pytest.fixture
def pager_check_in_repository() -> FakeCheckInRepository:
    service = Service(
        name="Sunday Service",
        starts_at=datetime(2026, 10, 4, 19, 0),
    )

    family = Family()

    child = Child(
        family_id=family.id,
        full_name="Test Child",
        birth_date=datetime(2021, 1, 1).date(),
    )

    session = Session(
        service_id=service.id,
        room_id=uuid4(),
        name="Kids 3-5",
        min_age_years=3,
        max_age_years=5,
        status=SessionStatus.OPEN,
    )

    return FakeCheckInRepository(
        child=child,
        family=family,
        session=session,
        service=service,
    )


def make_pager_check_in_request(
    repository: FakeCheckInRepository,
    pager_id: UUID | None = None,
) -> CheckInRequest:
    return CheckInRequest(
        child_id=repository.child.id,
        session_id=repository.session.id,
        occurred_at=datetime(2026, 10, 4, 18, 50),
        pager_id=pager_id,
    )


def test_check_in_with_available_pager(
    pager_check_in_repository: FakeCheckInRepository,
) -> None:
    repository = pager_check_in_repository
    pager = Pager(code="1-01")
    repository.pagers[pager.id] = pager

    request = make_pager_check_in_request(repository, pager.id)
    result = check_in_child(request, repository)

    assert len(repository.added_attendances) == 1
    assert repository.added_attendances[0].id == result.attendance_id

    assert len(repository.added_pager_assignments) == 1
    assignment = repository.added_pager_assignments[0]

    assert assignment.pager_id == pager.id
    assert assignment.family_id == repository.family.id
    assert assignment.service_id == repository.service.id
    assert assignment.assigned_at == request.occurred_at
    assert assignment.released_at is None


def test_check_in_without_pager_creates_no_assignment(
    pager_check_in_repository: FakeCheckInRepository,
) -> None:
    repository = pager_check_in_repository

    check_in_child(
        make_pager_check_in_request(repository),
        repository,
    )

    assert len(repository.added_attendances) == 1
    assert repository.added_pager_assignments == []


def test_check_in_with_unknown_pager(
    pager_check_in_repository: FakeCheckInRepository,
) -> None:
    repository = pager_check_in_repository

    with pytest.raises(PagerNotFoundError):
        check_in_child(
            make_pager_check_in_request(repository, uuid4()),
            repository,
        )

    assert repository.added_attendances == []
    assert repository.added_pager_assignments == []


def test_check_in_with_inactive_pager(
    pager_check_in_repository: FakeCheckInRepository,
) -> None:
    repository = pager_check_in_repository
    pager = Pager(code="1-01", is_active=False)
    repository.pagers[pager.id] = pager

    with pytest.raises(PagerInactiveError):
        check_in_child(
            make_pager_check_in_request(repository, pager.id),
            repository,
        )

    assert repository.added_attendances == []
    assert repository.added_pager_assignments == []


@pytest.mark.parametrize(
    "conflict",
    ["other_family", "other_service", "other_pager"],
)
def test_check_in_rejects_conflicting_pager_assignment(
    pager_check_in_repository: FakeCheckInRepository,
    conflict: str,
) -> None:
    repository = pager_check_in_repository
    pager = Pager(code="1-01")
    repository.pagers[pager.id] = pager

    existing = PagerAssignment(
        pager_id=uuid4() if conflict == "other_pager" else pager.id,
        family_id=(uuid4() if conflict == "other_family" else repository.family.id),
        service_id=(uuid4() if conflict == "other_service" else repository.service.id),
        assigned_at=datetime(2026, 10, 4, 18, 30),
    )

    repository.pager_assignments.append(existing)

    with pytest.raises(PagerAlreadyAssignedError):
        check_in_child(
            make_pager_check_in_request(repository, pager.id),
            repository,
        )

    assert repository.added_attendances == []
    assert repository.added_pager_assignments == []
    assert repository.pager_assignments == [existing]


@pytest.mark.parametrize("select_existing_pager", [True, False])
def test_check_in_preserves_existing_family_pager(
    pager_check_in_repository: FakeCheckInRepository,
    select_existing_pager: bool,
) -> None:
    repository = pager_check_in_repository
    pager = Pager(code="1-01")
    repository.pagers[pager.id] = pager

    existing = PagerAssignment(
        pager_id=pager.id,
        family_id=repository.family.id,
        service_id=repository.service.id,
        assigned_at=datetime(2026, 10, 4, 18, 30),
    )

    repository.pager_assignments.append(existing)

    check_in_child(
        make_pager_check_in_request(
            repository,
            pager.id if select_existing_pager else None,
        ),
        repository,
    )

    assert len(repository.added_attendances) == 1
    assert repository.added_pager_assignments == []
    assert repository.pager_assignments == [existing]
    assert existing.is_active


def test_check_in_reuses_released_pager(
    pager_check_in_repository: FakeCheckInRepository,
) -> None:
    repository = pager_check_in_repository
    pager = Pager(code="1-01")
    repository.pagers[pager.id] = pager

    previous = PagerAssignment(
        pager_id=pager.id,
        family_id=repository.family.id,
        service_id=repository.service.id,
        assigned_at=datetime(2026, 10, 4, 18, 0),
        released_at=datetime(2026, 10, 4, 18, 30),
    )

    repository.pager_assignments.append(previous)

    check_in_child(
        make_pager_check_in_request(repository, pager.id),
        repository,
    )

    assert len(repository.added_attendances) == 1
    assert len(repository.added_pager_assignments) == 1
    assert repository.added_pager_assignments[0].id != previous.id
    assert previous.released_at == datetime(2026, 10, 4, 18, 30)


def test_invalid_check_in_does_not_assign_pager(
    pager_check_in_repository: FakeCheckInRepository,
) -> None:
    repository = pager_check_in_repository
    pager = Pager(code="1-01")
    repository.pagers[pager.id] = pager

    repository.active_attendances.append(
        Attendance(
            child_id=repository.child.id,
            session_id=repository.session.id,
            checked_in_at=datetime(2026, 10, 4, 18, 30),
        )
    )

    with pytest.raises(ChildAlreadyCheckedInError):
        check_in_child(
            make_pager_check_in_request(repository, pager.id),
            repository,
        )

    assert repository.added_attendances == []
    assert repository.added_pager_assignments == []
