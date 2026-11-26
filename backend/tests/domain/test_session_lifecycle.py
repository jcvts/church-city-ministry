import pytest

from church_city_kids.domain.errors import (
    InvalidSessionStatusTransitionError,
    SessionHasActiveAttendancesError,
)
from church_city_kids.domain.scheduling import (
    Session,
    SessionStatus,
)


def make_session(
    status: SessionStatus = SessionStatus.SCHEDULED,
) -> Session:
    from uuid import uuid4

    return Session(
        service_id=uuid4(),
        room_id=uuid4(),
        name="Sala Infantil",
        min_age_years=3,
        max_age_years=5,
        status=status,
    )


def test_scheduled_session_can_be_opened() -> None:
    session = make_session()

    session.open()

    assert session.status is SessionStatus.OPEN


def test_open_session_can_be_closed_without_active_attendances() -> None:
    session = make_session(SessionStatus.OPEN)

    session.close(active_attendances=0)

    assert session.status is SessionStatus.CLOSED


def test_open_session_cannot_be_closed_with_active_attendances() -> None:
    session = make_session(SessionStatus.OPEN)

    with pytest.raises(SessionHasActiveAttendancesError):
        session.close(active_attendances=1)

    assert session.status is SessionStatus.OPEN


@pytest.mark.parametrize(
    "status",
    [
        SessionStatus.OPEN,
        SessionStatus.CLOSED,
        SessionStatus.CANCELLED,
    ],
)
def test_non_scheduled_session_cannot_be_opened(
    status: SessionStatus,
) -> None:
    session = make_session(status)

    with pytest.raises(InvalidSessionStatusTransitionError):
        session.open()


@pytest.mark.parametrize(
    "status",
    [
        SessionStatus.SCHEDULED,
        SessionStatus.CLOSED,
        SessionStatus.CANCELLED,
    ],
)
def test_non_open_session_cannot_be_closed(
    status: SessionStatus,
) -> None:
    session = make_session(status)

    with pytest.raises(InvalidSessionStatusTransitionError):
        session.close(active_attendances=0)
