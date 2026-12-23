"""Persist local ministry identity and initial setup completion."""

import sqlalchemy as sa
from alembic import op

revision = "e6b71d3f0a52"
down_revision = "d924c11a7e53"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ministry_profile",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("church_name", sa.String(120), nullable=False),
        sa.Column("ministry_name", sa.String(120), nullable=False),
        sa.Column(
            "setup_completed", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.CheckConstraint("id = 1", name="ck_ministry_profile_singleton"),
        sa.CheckConstraint(
            "length(trim(church_name)) BETWEEN 1 AND 120",
            name="ck_ministry_profile_church_name",
        ),
        sa.CheckConstraint(
            "length(trim(ministry_name)) BETWEEN 1 AND 120",
            name="ck_ministry_profile_ministry_name",
        ),
    )
    # New databases migrate before the installer creates the administrator.
    # Upgrading an installation that already has operational data or accounts
    # must not automatically put its administrator into first-run setup.
    op.execute(
        sa.text(
            """
            INSERT INTO ministry_profile (
                id, church_name, ministry_name, setup_completed
            )
            SELECT 1, 'Church City Arapiraca', 'Ministério Kids',
                CASE WHEN EXISTS (SELECT 1 FROM users)
                    OR EXISTS (SELECT 1 FROM rooms)
                    OR EXISTS (SELECT 1 FROM services)
                    OR EXISTS (SELECT 1 FROM recurring_service_schedules)
                    OR EXISTS (SELECT 1 FROM families)
                    OR EXISTS (SELECT 1 FROM guardians)
                    OR EXISTS (SELECT 1 FROM children)
                    OR EXISTS (SELECT 1 FROM pagers)
                    OR EXISTS (SELECT 1 FROM volunteers)
                THEN 1 ELSE 0 END
            """
        )
    )


def downgrade() -> None:
    changed = (
        op.get_bind()
        .execute(
            sa.text(
                """
                SELECT COUNT(*) FROM ministry_profile
                WHERE church_name <> 'Church City Arapiraca'
                    OR ministry_name <> 'Ministério Kids'
                    OR setup_completed = 1
                """
            )
        )
        .scalar_one()
    )
    if changed:
        raise RuntimeError("Downgrade would erase ministry configuration")
    op.drop_table("ministry_profile")
