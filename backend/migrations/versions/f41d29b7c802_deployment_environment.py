"""Distinguish real and synthetic databases, including their backup snapshots."""

from alembic import op
from sqlalchemy import text

revision = "f41d29b7c802"
down_revision = "e6b71d3f0a52"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SQLite supports adding a checked column without rebuilding the singleton.
    # Every existing database is real; only the isolated demo builder may
    # mark a brand-new, unpublished database as demonstration.
    op.execute(
        "ALTER TABLE ministry_profile ADD COLUMN environment VARCHAR(10) "
        "NOT NULL DEFAULT 'production' "
        "CONSTRAINT ck_ministry_profile_environment "
        "CHECK (environment IN ('production', 'demo'))"
    )


def downgrade() -> None:
    if (
        op.get_bind()
        .execute(
            text("SELECT COUNT(*) FROM ministry_profile WHERE environment = 'demo'")
        )
        .scalar_one()
    ):
        raise RuntimeError("Cannot remove the demonstration isolation marker")
    op.drop_column("ministry_profile", "environment")
