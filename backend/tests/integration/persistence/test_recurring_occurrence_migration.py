import importlib.util
from datetime import date, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.recurring_service_availability import (
    update_occurrence_availability,
)


def test_cancellation_migration_preserves_started_occurrences() -> None:
    path = (
        Path(__file__).resolve().parents[3]
        / "migrations/versions/e8214c2b6d93_cancelled_recurring_occurrences.py"
    )
    spec = importlib.util.spec_from_file_location("cancelled_occurrences", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE recurring_service_schedules "
            "(id INTEGER PRIMARY KEY, is_active BOOLEAN NOT NULL)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE services (id TEXT PRIMARY KEY, "
            "recurring_schedule_id INTEGER, starts_at DATETIME NOT NULL)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE sessions (id TEXT PRIMARY KEY, service_id TEXT, status TEXT)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE attendances (id TEXT PRIMARY KEY, session_id TEXT)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE pager_assignments (id TEXT PRIMARY KEY, service_id TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO recurring_service_schedules VALUES (1, 0), (2, 1)"
        )
        today = date.today()
        starts = f"{today} 18:00:00"
        names = (
            "scheduled",
            "open",
            "closed",
            "attendance",
            "pager",
            "no_sessions",
        )
        services = [(name, 1, starts) for name in names]
        services += [
            ("active_schedule", 2, starts),
            ("manual", None, starts),
            ("past", 1, f"{today - timedelta(days=1)} 18:00:00"),
        ]
        connection.exec_driver_sql("INSERT INTO services VALUES (?, ?, ?)", services)
        connection.exec_driver_sql(
            "INSERT INTO sessions VALUES (?, ?, ?)",
            [
                ("s1", "scheduled", "scheduled"),
                ("s2", "open", "OPEN"),
                ("s3", "closed", "closed"),
                ("s4", "attendance", "scheduled"),
                ("s5", "pager", "scheduled"),
            ],
        )
        connection.exec_driver_sql("INSERT INTO attendances VALUES ('a1', 's4')")
        connection.exec_driver_sql(
            "INSERT INTO pager_assignments VALUES ('p1', 'pager')"
        )

        def cancelled() -> set[str]:
            return set(
                connection.exec_driver_sql(
                    "SELECT id FROM services WHERE is_cancelled = 1"
                ).scalars()
            )

        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            assert cancelled() == {"scheduled", "no_sessions"}
            services_count = connection.exec_driver_sql(
                "SELECT COUNT(*) FROM services"
            ).scalar()
            sessions_count = connection.exec_driver_sql(
                "SELECT COUNT(*) FROM sessions"
            ).scalar()
            assert services_count == 9
            assert sessions_count == 5
            with pytest.raises(RuntimeError, match="erase recurring occurrence"):
                migration.downgrade()

        # The current runtime policy also sees confirmed volunteer work.
        connection.exec_driver_sql(
            "CREATE TABLE volunteer_participations "
            "(id TEXT PRIMARY KEY, service_id TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO volunteer_participations VALUES ('v1', 'no_sessions')"
        )

        # Exercise the current update policy against the migrated SQLite records.
        with Session(bind=connection) as session:
            update_occurrence_availability(session, 1, True, today)
            assert cancelled() == set()
            update_occurrence_availability(session, 1, False, today)
            assert cancelled() == {"scheduled"}
            update_occurrence_availability(session, 1, True, today + timedelta(days=1))
            assert cancelled() == {"scheduled"}
            session.commit()
    engine.dispose()
