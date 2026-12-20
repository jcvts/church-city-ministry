import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_attendance_regularization_migration_preserves_history() -> None:
    path = (
        Path(__file__).resolve().parents[3]
        / "migrations/versions/b3d24e8ca901_attendance_regularization.py"
    )
    spec = importlib.util.spec_from_file_location(
        "attendance_regularization_migration", path
    )
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.exec_driver_sql("CREATE TABLE users (id CHAR(32) PRIMARY KEY)")
        connection.exec_driver_sql(
            "CREATE TABLE attendances ("
            "id CHAR(32) PRIMARY KEY, checked_in_at DATETIME NOT NULL, "
            "checked_out_at DATETIME, checked_out_by_guardian_id CHAR(32), "
            "CONSTRAINT ck_attendances_valid_checkout CHECK "
            "(checked_out_at IS NULL OR checked_out_at >= checked_in_at))"
        )
        connection.exec_driver_sql("INSERT INTO users (id) VALUES ('user1')")
        connection.exec_driver_sql(
            "INSERT INTO attendances (id, checked_in_at, checked_out_at) VALUES "
            "('old', '2026-12-18 18:00:00', NULL), "
            "('complete', '2026-12-18 18:00:00', '2026-12-18 20:00:00')"
        )
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()
            rows = connection.exec_driver_sql(
                "SELECT id, checked_out_at, regularized_at, regularized_by_user_id "
                "FROM attendances ORDER BY id"
            ).all()
            assert rows == [
                ("complete", "2026-12-18 20:00:00", None, None),
                ("old", None, None, None),
            ]
            connection.exec_driver_sql(
                "UPDATE attendances SET regularized_at='2026-12-19 18:00:00', "
                "regularized_by_user_id='user1' WHERE id='old'"
            )
            with pytest.raises(
                RuntimeError, match="erase attendance regularization history"
            ):
                migration.downgrade()
            assert (
                connection.exec_driver_sql(
                    "SELECT checked_out_at FROM attendances WHERE id='old'"
                ).scalar_one()
                is None
            )
    engine.dispose()
