from uuid import UUID, uuid4

import pytest

from church_city_kids.application.manage_session import (
    SessionNotFoundError,
    close_session,
    open_session,
)
from church_city_kids.domain.errors import (
    InvalidSessionStatusTransitionError,
    SessionHasActiveAttendancesError,
)
from church_city_kids.domain.scheduling import (
    Session,
    SessionStatus,
)


class FakeManageSessionRepository:
    def __init__(
        self,
        session: Session | None,
        active_attendances: int = 0,
    ) -> None:
        self.session = session
        self.active_attendances = active_attendances
        self.saved_sessions: list[Session] = []
        self.count_calls = 0

    def get_session(self, session_id: UUID) -> Session | None:
        if self.session is None or self.session.id != session_id:
            return None
        return self.session

    def count_active_attendances(self, session_id: UUID) -> int:
        self.count_calls += 1
        return self.active_attendances

    def save_session(self, session: Session) -> None:
        self.saved_sessions.append(session)


def make_session(
    status: SessionStatus = SessionStatus.SCHEDULED,
) -> Session:
    return Session(
        service_id=uuid4(),
        room_id=uuid4(),
        name="Sala Infantil",
        min_age_years=3,
        max_age_years=5,
        status=status,
    )


def test_open_session_successfully() -> None:
    session = make_session()
    repository = FakeManageSessionRepository(session)

    result = open_session(session.id, repository)

    assert result.session_id == session.id
    assert result.status == "open"
    assert session.status is SessionStatus.OPEN
    assert repository.saved_sessions == [session]
    assert repository.count_calls == 0


def test_open_session_rejects_unknown_session() -> None:
    repository = FakeManageSessionRepository(None)

    with pytest.raises(SessionNotFoundError):
        open_session(uuid4(), repository)

    assert repository.saved_sessions == []


def test_open_session_rejects_invalid_transition() -> None:
    session = make_session(SessionStatus.CLOSED)
    repository = FakeManageSessionRepository(session)

    with pytest.raises(InvalidSessionStatusTransitionError):
        open_session(session.id, repository)

    assert repository.saved_sessions == []


def test_close_session_successfully() -> None:
    session = make_session(SessionStatus.OPEN)
    repository = FakeManageSessionRepository(
        session,
        active_attendances=0,
    )

    result = close_session(session.id, repository)

    assert result.session_id == session.id
    assert result.status == "closed"
    assert session.status is SessionStatus.CLOSED
    assert repository.saved_sessions == [session]
    assert repository.count_calls == 1


def test_close_session_rejects_unknown_session() -> None:
    repository = FakeManageSessionRepository(None)

    with pytest.raises(SessionNotFoundError):
        close_session(uuid4(), repository)

    assert repository.saved_sessions == []
    assert repository.count_calls == 0


def test_close_session_rejects_active_attendances() -> None:
    session = make_session(SessionStatus.OPEN)
    repository = FakeManageSessionRepository(
        session,
        active_attendances=2,
    )

    with pytest.raises(SessionHasActiveAttendancesError):
        close_session(session.id, repository)

    assert session.status is SessionStatus.OPEN
    assert repository.saved_sessions == []
    assert repository.count_calls == 1


def test_close_session_rejects_invalid_transition() -> None:
    session = make_session(SessionStatus.SCHEDULED)
    repository = FakeManageSessionRepository(session)

    with pytest.raises(InvalidSessionStatusTransitionError):
        close_session(session.id, repository)

    assert repository.saved_sessions == []
