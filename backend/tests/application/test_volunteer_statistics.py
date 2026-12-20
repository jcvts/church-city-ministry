from dataclasses import replace
from datetime import date, datetime
from uuid import uuid4

import pytest

from church_city_kids.application.volunteer_statistics import (
    VolunteerStatisticEntry,
    VolunteerStatisticsFilter,
    build_volunteer_statistics,
)


def test_confirmed_work_is_independent_of_planning() -> None:
    filters = VolunteerStatisticsFilter(date(2026, 10, 1), date(2026, 11, 30))
    item = VolunteerStatisticEntry(
        uuid4(),
        "Culto",
        datetime(2026, 10, 18, 10),
        uuid4(),
        "Ana",
        True,
        "monitor",
        uuid4(),
        "Sala 1",
    )
    substitute = replace(item, volunteer_id=uuid4(), volunteer_name="Beatriz")
    reception = replace(
        substitute,
        service_id=uuid4(),
        service_starts_at=datetime(2026, 11, 1, 10),
        role="reception",
        room_id=None,
        room_name=None,
    )
    report = build_volunteer_statistics(filters, [item], [substitute, reception])
    assert report.planned_assignments == 1
    assert report.confirmed_participations == 2
    assert report.unique_volunteers == 1
    assert report.services_with_participation == 2
    assert [(x.label, x.planned, x.confirmed) for x in report.by_volunteer] == [
        ("Ana", 1, 0),
        ("Beatriz", 0, 2),
    ]
    assert [(x.key, x.confirmed) for x in report.by_role] == [
        ("monitor", 1),
        ("reception", 1),
    ]
    assert [x.key for x in report.by_month] == ["2026-10", "2026-11"]
    assert report.participations == [substitute, reception]


def test_empty_period_and_invalid_filters() -> None:
    filters = VolunteerStatisticsFilter(date(2026, 10, 1), date(2026, 10, 1))
    result = build_volunteer_statistics(filters, [], [])
    assert result.confirmed_participations == result.planned_assignments == 0
    assert result.unique_volunteers == result.services_with_participation == 0
    assert result.by_volunteer == result.by_room == []
    assert result.participations == []
    with pytest.raises(ValueError, match="End date"):
        replace(filters, end_date=date(2026, 9, 30)).validate()
    with pytest.raises(ValueError, match="Reception"):
        replace(filters, role="reception", room_id=uuid4()).validate()
