"""Store optional authorized photographs separately from attendance records."""

import sqlalchemy as sa
from alembic import op

revision = "f16a7b93c205"
down_revision = "e8214c2b6d93"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "child_photos",
        sa.Column("child_id", sa.Uuid(), nullable=False),
        sa.Column("image_jpeg", sa.LargeBinary(), nullable=False),
        sa.Column("consent_recorded_at", sa.DateTime(), nullable=False),
        sa.Column("consent_recorded_by_user_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["child_id"], ["children.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["consent_recorded_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("child_id"),
    )


def downgrade() -> None:
    count = (
        op.get_bind().execute(sa.text("SELECT COUNT(*) FROM child_photos")).scalar_one()
    )
    if count:
        raise RuntimeError("Downgrade would erase child photographs")
    op.drop_table("child_photos")
