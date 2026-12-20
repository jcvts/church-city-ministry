"""Support service-level reception and distinguish confirmed volunteer work."""

import sqlalchemy as sa
from alembic import op

revision = "aa82bc10f6d4"
down_revision = "f16a7b93c205"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("volunteer_assignments") as batch:
        batch.alter_column("session_id", existing_type=sa.Uuid(), nullable=True)
        batch.create_check_constraint(
            "ck_volunteer_assignments_reception_session",
            "session_id IS NOT NULL OR (role IS NOT NULL AND role = 'reception')",
        )
    op.create_table(
        "volunteer_participations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("service_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("volunteer_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(), nullable=False),
        sa.Column("confirmed_by_user_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["service_id"], ["services.id"]),
        sa.ForeignKeyConstraint(["volunteer_id"], ["volunteers.id"]),
        sa.ForeignKeyConstraint(["confirmed_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["session_id", "service_id"],
            ["sessions.id", "sessions.service_id"],
            name="fk_volunteer_participations_session_service",
        ),
        sa.UniqueConstraint(
            "service_id",
            "volunteer_id",
            name="uq_volunteer_participations_service_volunteer",
        ),
        sa.CheckConstraint(
            "(role = 'monitor' AND session_id IS NOT NULL) OR "
            "(role = 'reception' AND session_id IS NULL)",
            name="ck_volunteer_participations_role_session",
        ),
    )


def downgrade() -> None:
    connection = op.get_bind()
    actual_count = connection.execute(
        sa.text("SELECT COUNT(*) FROM volunteer_participations")
    ).scalar_one()
    reception_count = connection.execute(
        sa.text("SELECT COUNT(*) FROM volunteer_assignments WHERE session_id IS NULL")
    ).scalar_one()
    if actual_count or reception_count:
        raise RuntimeError("Downgrade would erase volunteer schedule data")
    op.drop_table("volunteer_participations")
    with op.batch_alter_table("volunteer_assignments") as batch:
        batch.drop_constraint(
            "ck_volunteer_assignments_reception_session", type_="check"
        )
        batch.alter_column("session_id", existing_type=sa.Uuid(), nullable=False)
