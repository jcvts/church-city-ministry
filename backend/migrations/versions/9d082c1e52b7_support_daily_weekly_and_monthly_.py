"""Support daily, weekly, and monthly recurring services.

Revision ID: 9d082c1e52b7
Revises: a55dccea784d
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9d082c1e52b7"
down_revision: str | Sequence[str] | None = "a55dccea784d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("recurring_service_schedules") as batch_op:
        batch_op.add_column(
            sa.Column(
                "frequency",
                sa.String(),
                nullable=False,
                server_default="weekly",
            )
        )
        batch_op.add_column(sa.Column("start_date", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("day_of_month", sa.Integer(), nullable=True))
        batch_op.drop_constraint(
            "ck_recurring_schedules_weekday",
            type_="check",
        )
        batch_op.alter_column(
            "weekday",
            existing_type=sa.Integer(),
            nullable=True,
        )
        batch_op.create_check_constraint(
            "ck_recurring_schedules_weekday",
            "weekday IS NULL OR weekday BETWEEN 0 AND 6",
        )
        batch_op.create_check_constraint(
            "ck_recurring_schedules_frequency",
            "frequency IN ('daily', 'weekly', 'monthly')",
        )
        batch_op.create_check_constraint(
            "ck_recurring_schedules_day_of_month",
            "day_of_month IS NULL OR day_of_month BETWEEN 1 AND 31",
        )


def downgrade() -> None:
    connection = op.get_bind()

    incompatible_count = connection.execute(
        sa.text(
            "SELECT COUNT(*) FROM recurring_service_schedules "
            "WHERE frequency != 'weekly' "
            "OR weekday IS NULL "
            "OR start_date IS NOT NULL "
            "OR day_of_month IS NOT NULL"
        )
    ).scalar_one()

    if incompatible_count:
        raise RuntimeError(
            "Cannot downgrade while recurring schedules contain "
            "data incompatible with the previous schema. "
            "Remove or convert them first."
        )

    with op.batch_alter_table("recurring_service_schedules") as batch_op:
        batch_op.drop_constraint(
            "ck_recurring_schedules_day_of_month",
            type_="check",
        )
        batch_op.drop_constraint(
            "ck_recurring_schedules_frequency",
            type_="check",
        )
        batch_op.drop_constraint(
            "ck_recurring_schedules_weekday",
            type_="check",
        )

        batch_op.alter_column(
            "weekday",
            existing_type=sa.Integer(),
            nullable=False,
        )

        batch_op.create_check_constraint(
            "ck_recurring_schedules_weekday",
            "weekday BETWEEN 0 AND 6",
        )

        batch_op.drop_column("day_of_month")
        batch_op.drop_column("start_date")
        batch_op.drop_column("frequency")
