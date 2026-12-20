from datetime import date, timedelta

import pytest

from church_city_kids.application.volunteer_schedule import (
    InvalidPlanningWindowError,
    ScheduleKind,
    can_edit_schedule,
    dates_to_materialize,
)


@pytest.mark.parametrize(
    ("role", "kind", "offset", "expected"),
    [
        ("admin", "planned", 1, True),
        ("volunteer", "planned", 1, False),
        ("admin", "planned", -1, False),
        ("volunteer", "planned", -1, False),
        ("admin", "planned", 0, True),
        ("volunteer", "planned", 0, True),
        ("admin", "actual", 1, False),
        ("volunteer", "actual", 1, False),
        ("admin", "actual", -1, True),
        ("volunteer", "actual", -1, False),
        ("admin", "actual", 0, True),
        ("volunteer", "actual", 0, True),
    ],
)
def test_schedule_permissions(
    role: str, kind: ScheduleKind, offset: int, expected: bool
) -> None:
    today = date(2026, 12, 20)
    assert (
        can_edit_schedule(today + timedelta(days=offset), today, role, kind) == expected
    )


def test_materialization_does_not_invent_past_services() -> None:
    today = date(2026, 12, 20)
    assert dates_to_materialize(
        today - timedelta(days=2), today + timedelta(days=2), today
    ) == [today, today + timedelta(days=1), today + timedelta(days=2)]
    assert (
        dates_to_materialize(
            today - timedelta(days=2), today - timedelta(days=1), today
        )
        == []
    )


@pytest.mark.parametrize("offset", [-1, 62])
def test_planning_window_is_bounded(offset: int) -> None:
    today = date(2026, 12, 20)
    with pytest.raises(InvalidPlanningWindowError):
        dates_to_materialize(today, today + timedelta(days=offset), today)
