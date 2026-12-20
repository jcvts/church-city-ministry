from datetime import date, timedelta
from uuid import uuid4

import pytest

from church_city_kids.application.session_closure_history import SessionClosureContext
from church_city_kids.domain.errors import InvalidSessionStatusTransitionError
from church_city_kids.domain.scheduling import Session, SessionStatus


@pytest.mark.parametrize("status", list(SessionStatus))
def test_reopen_domain_transition(status: SessionStatus) -> None:
    session = Session(
        service_id=uuid4(),
        room_id=uuid4(),
        name="Sala",
        min_age_years=3,
        max_age_years=5,
        status=status,
    )
    if status is SessionStatus.CLOSED:
        session.reopen()
        assert session.status is SessionStatus.OPEN
    else:
        with pytest.raises(InvalidSessionStatusTransitionError):
            session.reopen()
        assert session.status is status


def test_context_allows_reopening_only_closed_current_service() -> None:
    today = date(2026, 12, 20)
    assert SessionClosureContext("closed", today, False).can_reopen(today)
    assert not SessionClosureContext("open", today, False).can_reopen(today)
    assert not SessionClosureContext("closed", today, True).can_reopen(today)
    for offset in (-1, 1):
        context = SessionClosureContext("closed", today + timedelta(days=offset), False)
        assert not context.can_reopen(today)
