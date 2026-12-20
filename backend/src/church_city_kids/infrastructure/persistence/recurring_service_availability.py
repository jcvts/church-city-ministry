from datetime import date, datetime, time

from sqlalchemy import text
from sqlalchemy.orm import Session

# A session that has left "scheduled" (including a closed session) is evidence
# that the service has taken place. Attendance and pager history are additional
# safeguards for legacy data. Actual volunteer participation is operational
# history; planned assignments by themselves remain preparation.
CANCEL_UNUSED_OCCURRENCES_SQL = """
UPDATE services
SET is_cancelled = 1
WHERE recurring_schedule_id = :schedule_id
  AND starts_at >= :day_start
  AND is_cancelled = 0
  AND NOT EXISTS (
      SELECT 1 FROM sessions
      WHERE sessions.service_id = services.id
        AND lower(sessions.status) <> 'scheduled'
  )
  AND NOT EXISTS (
      SELECT 1 FROM attendances
      JOIN sessions ON sessions.id = attendances.session_id
      WHERE sessions.service_id = services.id
  )
  AND NOT EXISTS (
      SELECT 1 FROM pager_assignments
      WHERE pager_assignments.service_id = services.id
  )
  AND NOT EXISTS (
      SELECT 1 FROM volunteer_participations
      WHERE volunteer_participations.service_id = services.id
  )
"""

RESTORE_OCCURRENCES_SQL = """
UPDATE services
SET is_cancelled = 0
WHERE recurring_schedule_id = :schedule_id
  AND starts_at >= :day_start
  AND is_cancelled = 1
"""


def update_occurrence_availability(
    session: Session,
    schedule_id: int,
    is_active: bool,
    today: date,
) -> None:
    """Update materialized occurrences without changing their IDs or history.

    The caller owns the transaction and recurring generation/session locks.
    Past cancelled occurrences are intentionally not restored.
    """
    statement = RESTORE_OCCURRENCES_SQL if is_active else CANCEL_UNUSED_OCCURRENCES_SQL
    session.execute(
        text(statement),
        {
            "schedule_id": schedule_id,
            "day_start": datetime.combine(today, time.min).isoformat(sep=" "),
        },
    )
