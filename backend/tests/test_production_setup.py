"""Exercise setup against real migrations and disposable SQLite databases."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from church_city_kids.production import (
    APP_ROOT,
    DATABASE_NAME,
    KEY_NAME,
    admin_state,
    bootstrap_initial_admin,
    configure_database,
    prepare_database,
    require_ready,
)


class ProductionSetupTests(TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        env = patch.dict(os.environ, {"CHURCH_CITY_JWT_SECRET_KEY": "x" * 48})
        env.start()
        self.addCleanup(env.stop)
        self.data = root / "Dados com espaço"
        self.database = self.data / DATABASE_NAME
        self.key = self.data / KEY_NAME
        self.ini = APP_ROOT / "alembic.ini"
        self.frontend = root / "frontend"
        (self.frontend / "assets").mkdir(parents=True)
        (self.frontend / "assets" / "app.js").write_text("console.log(1)")
        (self.frontend / "index.html").write_text("<html>Built</html>")

    def test_prepare_new_and_idempotent(self) -> None:
        self.assertTrue(prepare_database(self.data, self.ini))
        first = self.database.read_bytes()
        first_key = self.key.read_bytes()
        self.assertGreaterEqual(len(first_key), 32)
        self.assertFalse(prepare_database(self.data, self.ini))
        self.assertEqual(self.database.read_bytes(), first)
        self.assertEqual(self.key.read_bytes(), first_key)
        self.assertEqual(admin_state(self.database), (False, False))
        self.assertEqual(os.environ["CHURCH_CITY_KIDS_DB_PATH"], str(self.database))
        self.assertNotIn("CHURCH_CITY_JWT_SECRET_KEY", os.environ)

    def test_readiness_requires_admin_and_preserves_password(self) -> None:
        prepare_database(self.data, self.ini)
        with self.assertRaisesRegex(ValueError, "No active administrator"):
            require_ready(self.data, self.ini, self.frontend)
        self.assertTrue(
            bootstrap_initial_admin(
                self.data, self.ini, "test.admin", "example-password-one"
            )
        )
        with closing(sqlite3.connect(self.database)) as connection:
            first = connection.execute("SELECT password_hash FROM users").fetchone()
        self.assertFalse(
            bootstrap_initial_admin(
                self.data, self.ini, "other.admin", "example-password-two"
            )
        )
        with closing(sqlite3.connect(self.database)) as connection:
            current = connection.execute("SELECT password_hash FROM users").fetchall()
        self.assertEqual(current, [first])
        self.assertEqual(admin_state(self.database), (True, True))
        self.assertEqual(
            require_ready(self.data, self.ini, self.frontend), self.frontend.resolve()
        )

    def test_existing_old_schema_is_never_migrated(self) -> None:
        self.data.mkdir()
        with closing(sqlite3.connect(self.database)) as connection:
            connection.execute("CREATE TABLE alembic_version (version_num TEXT)")
            connection.execute("INSERT INTO alembic_version VALUES ('old')")
            connection.commit()
        before = self.database.read_bytes()
        with self.assertRaisesRegex(ValueError, "schema differs"):
            prepare_database(self.data, self.ini)
        self.assertEqual(self.database.read_bytes(), before)
        self.assertFalse(self.key.exists())

    def test_missing_key_for_existing_database_is_not_replaced(self) -> None:
        prepare_database(self.data, self.ini)
        self.key.unlink()
        before = self.database.read_bytes()
        with self.assertRaisesRegex(ValueError, "JWT key is missing"):
            prepare_database(self.data, self.ini)
        self.assertFalse(self.key.exists())
        self.assertEqual(self.database.read_bytes(), before)

    def test_missing_database_with_existing_key_is_not_recreated(self) -> None:
        self.data.mkdir()
        self.key.write_text("x" * 48)
        with self.assertRaisesRegex(ValueError, "existing key/backups"):
            prepare_database(self.data, self.ini)
        self.assertFalse(self.database.exists())
        self.assertEqual(self.key.read_text(), "x" * 48)

    def test_failed_migration_does_not_publish_database(self) -> None:
        with (
            patch("alembic.command.upgrade", side_effect=RuntimeError("failure")),
            self.assertRaisesRegex(RuntimeError, "failure"),
        ):
            prepare_database(self.data, self.ini)
        self.assertFalse(self.database.exists())
        self.assertFalse(self.key.exists())
        self.assertEqual(os.environ["CHURCH_CITY_KIDS_DB_PATH"], str(self.database))

    def test_relative_and_application_data_paths_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "absolute"):
            configure_database(Path("relative"))
        with self.assertRaisesRegex(ValueError, "outside"):
            configure_database(APP_ROOT / "data")

    def test_readiness_does_not_create_missing_database(self) -> None:
        with self.assertRaisesRegex(ValueError, "Database not found"):
            require_ready(self.data, self.ini, self.frontend)
        self.assertFalse(self.data.exists())
