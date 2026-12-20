"""Preserve session closure and reopening history independently of session state."""

import sqlalchemy as sa
from alembic import op

revision = "d924c11a7e53"
down_revision = "aa82bc10f6d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "session_closure_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(10), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.CheckConstraint(
            "(action = 'closed' AND reason IS NULL) OR "
            "(action = 'reopened' AND reason IS NOT NULL "
            "AND length(trim(reason)) BETWEEN 1 AND 500)",
            name="ck_session_closure_events_action_reason",
        ),
    )
    op.create_index(
        "ix_session_closure_events_session_time",
        "session_closure_events",
        ["session_id", "occurred_at"],
    )


def downgrade() -> None:
    count = (
        op.get_bind()
        .execute(sa.text("SELECT COUNT(*) FROM session_closure_events"))
        .scalar_one()
    )
    if count:
        raise RuntimeError("Downgrade would erase session closure history")
    op.drop_index(
        "ix_session_closure_events_session_time",
        table_name="session_closure_events",
    )
    op.drop_table("session_closure_events")
