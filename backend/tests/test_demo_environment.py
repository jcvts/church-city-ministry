"""Integration checks using only disposable databases."""

import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch

from church_city_kids.demo_environment import (
    ADMIN_USERNAME,
    VOLUNTEER_USERNAME,
    prepare_demo,
    validate_demo,
)
from church_city_kids.infrastructure.security.passwords import PasswordHasher
from church_city_kids.production import (
    APP_ROOT,
    DATABASE_NAME,
    KEY_NAME,
    bootstrap_initial_admin,
    prepare_database,
    require_database_environment,
)
from church_city_kids.production_upgrade import migrate_snapshot


class DemoEnvironmentTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(temporary.name).resolve()
        self.data = self.root / "ChurchCityKids" / "Demo"
        self.real = self.root / "real"
        self.ini = APP_ROOT / "alembic.ini"
        self.today = date(2026, 12, 23)

    def test_seed_and_reset_are_isolated(self) -> None:
        prepare_database(self.real, self.ini)
        bootstrap_initial_admin(
            self.real, self.ini, "real.admin", "test-password-not-for-use"
        )
        original = (self.real / DATABASE_NAME).read_bytes()
        original_key = (self.real / KEY_NAME).read_bytes()
        credentials = prepare_demo(self.data, self.ini, today=self.today)
        assert credentials is not None
        self.assertEqual(credentials.admin_password, "ChurchCityDemo2026!")
        self.assertEqual(credentials.volunteer_password, "ChurchCityDemo2026!")
        database = validate_demo(self.data, self.ini)
        with closing(sqlite3.connect(database)) as db:
            for table, count in (
                ("families", 24),
                ("children", 36),
                ("guardians", 48),
                ("child_guardians", 72),
                ("child_photos", 0),
                ("rooms", 4),
                ("pagers", 30),
                ("volunteers", 12),
                ("services", 6),
                ("volunteer_assignments", 30),
                ("volunteer_participations", 20),
                ("session_closure_events", 16),
            ):
                self.assertEqual(
                    db.execute(f"SELECT count(*) FROM {table}").fetchone(),
                    (count,),
                )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM guardians WHERE phone IS NOT NULL"
                ).fetchone(),
                (0,),
            )
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM attendances WHERE checked_out_at IS NULL"
                ).fetchone(),
                (0,),
            )
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM pager_assignments WHERE released_at IS NULL"
                ).fetchone(),
                (0,),
            )
            self.assertEqual(
                dict(db.execute("SELECT username, role FROM users")),
                {ADMIN_USERNAME: "admin", VOLUNTEER_USERNAME: "volunteer"},
            )
            hasher = PasswordHasher()
            for (password_hash,) in db.execute("SELECT password_hash FROM users"):
                self.assertTrue(hasher.verify("ChurchCityDemo2026!", password_hash))
                self.assertFalse(
                    hasher.verify("incorrect-demo-password", password_hash)
                )
        with closing(sqlite3.connect(self.real / DATABASE_NAME)) as db:
            row = db.execute("SELECT password_hash FROM users").fetchone()
            assert row is not None
            self.assertFalse(PasswordHasher().verify("ChurchCityDemo2026!", row[0]))
        initial_key = (self.data / KEY_NAME).read_bytes()
        self.assertNotEqual(initial_key, original_key)
        first = database.read_bytes()
        self.assertIsNone(prepare_demo(self.data, self.ini))
        self.assertEqual(database.read_bytes(), first)
        with self.assertRaises(ValueError):
            prepare_database(self.data, self.ini)
        with self.assertRaises(ValueError):
            require_database_environment(self.real / DATABASE_NAME, "demo")
        candidate = self.root / "candidate.db"
        shutil.copy2(database, candidate)
        with self.assertRaises(ValueError):
            migrate_snapshot(candidate, self.ini)
        with (
            patch(
                "church_city_kids.demo_environment._seed",
                side_effect=RuntimeError("synthetic seed failure"),
            ),
            self.assertRaisesRegex(RuntimeError, "synthetic seed failure"),
        ):
            prepare_demo(self.data, self.ini, reset=True)
        self.assertEqual(database.read_bytes(), first)
        self.assertEqual((self.data / KEY_NAME).read_bytes(), initial_key)
        renewed = prepare_demo(self.data, self.ini, today=self.today, reset=True)
        self.assertEqual(credentials, renewed)
        self.assertNotEqual((self.data / KEY_NAME).read_bytes(), initial_key)
        (archive,) = self.data.parent.glob("Demo-before-reset-*")
        self.assertEqual((archive / DATABASE_NAME).read_bytes(), first)
        self.assertEqual((self.real / DATABASE_NAME).read_bytes(), original)
        self.assertEqual((self.real / KEY_NAME).read_bytes(), original_key)

    def test_reject_real_data_even_when_placed_in_demo_folder(self) -> None:
        prepare_database(self.real, self.ini)
        self.data.parent.mkdir(parents=True)
        shutil.copytree(self.real, self.data)
        original = (self.data / DATABASE_NAME).read_bytes()
        for reset in (False, True):
            with self.assertRaises(ValueError):
                prepare_demo(self.data, self.ini, reset=reset)
        self.assertEqual((self.data / DATABASE_NAME).read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
