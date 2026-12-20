"""Record administrative attendance regularization independently of checkout."""

import sqlalchemy as sa
from alembic import op

revision = "b3d24e8ca901"
down_revision = "9d082c1e52b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("attendances") as batch:
        batch.add_column(sa.Column("regularized_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("regularized_by_user_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_attendances_regularized_by_user",
            "users",
            ["regularized_by_user_id"],
            ["id"],
        )
        batch.create_check_constraint(
            "ck_attendances_valid_regularization",
            "(regularized_at IS NULL AND regularized_by_user_id IS NULL) OR "
            "(regularized_at IS NOT NULL AND regularized_by_user_id IS NOT NULL "
            "AND checked_out_at IS NULL AND checked_out_by_guardian_id IS NULL "
            "AND regularized_at >= checked_in_at)",
        )


def downgrade() -> None:
    count = (
        op.get_bind()
        .execute(
            sa.text("SELECT COUNT(*) FROM attendances WHERE regularized_at IS NOT NULL")
        )
        .scalar_one()
    )
    if count:
        raise RuntimeError("Downgrade would erase attendance regularization history")
    with op.batch_alter_table("attendances") as batch:
        batch.drop_constraint("ck_attendances_valid_regularization", type_="check")
        batch.drop_constraint("fk_attendances_regularized_by_user", type_="foreignkey")
        batch.drop_column("regularized_by_user_id")
        batch.drop_column("regularized_at")
