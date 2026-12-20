"""Persist cancellation of unstarted recurring service occurrences."""

from datetime import date, datetime, time

import sqlalchemy as sa
from alembic import op

revision = "e8214c2b6d93"
down_revision = "b3d24e8ca901"
branch_labels = None
depends_on = None

BACKFILL_SQL = """
UPDATE services
SET is_cancelled = 1
WHERE recurring_schedule_id IN (
    SELECT id FROM recurring_service_schedules WHERE is_active = 0
)
  AND starts_at >= :day_start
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
"""


def upgrade() -> None:
    op.add_column(
        "services",
        sa.Column(
            "is_cancelled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.get_bind().execute(
        sa.text(BACKFILL_SQL),
        {"day_start": datetime.combine(date.today(), time.min).isoformat(sep=" ")},
    )


def downgrade() -> None:
    count = (
        op.get_bind()
        .execute(sa.text("SELECT COUNT(*) FROM services WHERE is_cancelled = 1"))
        .scalar_one()
    )
    if count:
        raise RuntimeError("Downgrade would erase recurring occurrence cancellations")
    op.drop_column("services", "is_cancelled")
