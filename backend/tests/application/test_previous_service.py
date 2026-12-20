from datetime import datetime

import pytest

from church_city_kids.application.attendance_regularization import is_previous_service


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2026-12-18T18:00", "2026-12-18T20:00", True),
        ("2026-12-19T09:00", "2026-12-19T11:00", True),
        ("2026-12-19T16:00", "2026-12-19T20:00", False),
        ("2026-12-18T18:00", None, True),
        ("2026-12-19T09:00", None, False),
        ("2026-12-19T18:00", "2026-12-19T20:00", False),
        ("2026-12-20T09:00", None, False),
    ],
)
def test_previous_service_classification(
    start: str, end: str | None, expected: bool
) -> None:
    assert (
        is_previous_service(
            starts_at=datetime.fromisoformat(start),
            ends_at=datetime.fromisoformat(end) if end is not None else None,
            current_starts_at=datetime(2026, 12, 19, 18),
            now=datetime(2026, 12, 19, 17),
        )
        is expected
    )
