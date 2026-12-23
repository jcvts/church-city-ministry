"""Real Alembic migrations against disposable copies of the production database."""

from __future__ import annotations

import shutil
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from alembic.script import ScriptDirectory

from church_city_kids.infrastructure.persistence.database_backup import (
    backup_sqlite_database,
)
from church_city_kids.production import (
    APP_ROOT,
    DATABASE_NAME,
    KEY_NAME,
    bootstrap_initial_admin,
    migration_config,
    prepare_database,
    require_current_schema,
)
from church_city_kids.production_upgrade import migrate_snapshot


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        import os

        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        self.data = self.root / "data"
        self.live = self.data / DATABASE_NAME
        self.ini = APP_ROOT / "alembic.ini"
        prepare_database(self.data, self.ini)
        bootstrap_initial_admin(
            self.data, self.ini, "test.admin", "a-valid-long-password"
        )
        self.key = (self.data / KEY_NAME).read_bytes()
        self.before = self.live.read_bytes()
        self.candidate = self.root / "candidate.db"
        backup_sqlite_database(self.live, self.candidate)

    def newer_revision(self, upgrade: str) -> Path:
        target = self.root / "new"
        target.mkdir()
        ini = target / "alembic.ini"
        shutil.copy2(self.ini, ini)
        shutil.copytree(self.ini.parent / "migrations", target / "migrations")
        head = ScriptDirectory.from_config(migration_config(ini)).get_current_head()
        revision = target / "migrations" / "versions" / "test_upgrade.py"
        revision.write_text(
            "from alembic import op\n"
            "revision = '1234abcdef90'\n"
            f"down_revision = {head!r}\n"
            "branch_labels = None\n"
            "depends_on = None\n"
            "def upgrade():\n"
            f"    {upgrade}\n"
            "def downgrade():\n"
            "    raise RuntimeError('not allowed')\n",
            encoding="utf-8",
        )
        return ini

    def assert_live_preserved(self) -> None:
        self.assertEqual(self.live.read_bytes(), self.before)
        self.assertEqual((self.data / KEY_NAME).read_bytes(), self.key)

    def test_same_schema(self) -> None:
        migrate_snapshot(self.candidate, self.ini)
        require_current_schema(self.candidate, self.ini)
        self.assert_live_preserved()

    def test_forward_migration(self) -> None:
        ini = self.newer_revision("op.execute('CREATE TABLE upgrade_probe (id INT)')")
        migrate_snapshot(self.candidate, ini)
        require_current_schema(self.candidate, ini)
        with closing(sqlite3.connect(self.candidate)) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM upgrade_probe").fetchone(), (0,)
            )
        self.assert_live_preserved()

    def test_failed_migration(self) -> None:
        ini = self.newer_revision("raise RuntimeError('synthetic migration failure')")
        with self.assertRaisesRegex(RuntimeError, "synthetic migration failure"):
            migrate_snapshot(self.candidate, ini)
        self.assert_live_preserved()

    def test_account_changes_refused(self) -> None:
        ini = self.newer_revision("op.execute('UPDATE users SET is_active = 0')")
        with self.assertRaisesRegex(ValueError, "altered existing accounts"):
            migrate_snapshot(self.candidate, ini)
        self.assert_live_preserved()

    def test_unknown_schema(self) -> None:
        with closing(sqlite3.connect(self.candidate)) as db:
            db.execute("UPDATE alembic_version SET version_num = 'unknown'")
            db.commit()
        with self.assertRaisesRegex(ValueError, "not supported"):
            migrate_snapshot(self.candidate, self.ini)
        self.assert_live_preserved()

    def test_live_path_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "candidate"):
            migrate_snapshot(self.live, self.ini)
        self.assert_live_preserved()


if __name__ == "__main__":
    unittest.main()
