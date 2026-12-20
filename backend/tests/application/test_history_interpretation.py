from datetime import datetime, timedelta

from church_city_kids.application.attendance_history import (
    HistoricalPager,
    attendance_status,
    historical_pager_codes,
)


def test_history_status_does_not_invent_checkout() -> None:
    start = datetime(2026, 10, 17, 9)
    end = start + timedelta(hours=2)
    assert (
        attendance_status(
            checked_out_at=None,
            regularized_at=None,
            service_starts_at=start,
            service_ends_at=end,
            service_is_cancelled=False,
            now=start,
        )
        == "present"
    )
    assert (
        attendance_status(
            checked_out_at=None,
            regularized_at=None,
            service_starts_at=start,
            service_ends_at=end,
            service_is_cancelled=False,
            now=end,
        )
        == "pending"
    )
    assert (
        attendance_status(
            checked_out_at=None,
            regularized_at=end,
            service_starts_at=start,
            service_ends_at=end,
            service_is_cancelled=True,
            now=end,
        )
        == "regularized"
    )
    assert (
        attendance_status(
            checked_out_at=end,
            regularized_at=None,
            service_starts_at=start,
            service_ends_at=end,
            service_is_cancelled=True,
            now=end,
        )
        == "checked_out"
    )
    assert (
        attendance_status(
            checked_out_at=None,
            regularized_at=None,
            service_starts_at=start,
            service_ends_at=None,
            service_is_cancelled=False,
            now=start + timedelta(days=1),
        )
        == "pending"
    )


def test_pager_history_uses_overlap_and_not_current_availability() -> None:
    start = datetime(2026, 10, 17, 9)
    hour = timedelta(hours=1)
    pagers = [
        HistoricalPager("B", start + hour, start + 2 * hour),
        HistoricalPager("A", start, start + hour),
        HistoricalPager("C", start + 3 * hour, None),
    ]
    assert historical_pager_codes(pagers, start, start + hour) == ["A"]
    assert historical_pager_codes(pagers, start + hour, start + 2 * hour) == ["B"]
    assert historical_pager_codes(pagers, start, start + 2 * hour) == ["A", "B"]
    assert historical_pager_codes(pagers, start + 2 * hour, start + 3 * hour) == []
    assert historical_pager_codes(pagers, start + 3 * hour, start + 3 * hour) == ["C"]
    assert historical_pager_codes(pagers, start + 2 * hour, start + 4 * hour) == ["C"]
