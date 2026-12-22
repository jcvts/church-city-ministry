"""Portable production backup tests, including the private CPython runtime."""

from __future__ import annotations

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from church_city_kids.production_backup import (
    decrypt_backup,
    encrypt_backup,
    manual_backup,
    recover_offline,
    replace_offline,
    rotate_session_key,
    safety_backup,
    validate_snapshot,
    verified_restore_source,
)

PASSWORD = "Café e uma senha longa 🔑"


class BackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.database = self.data / "church_city_kids.db"
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE people (id INTEGER PRIMARY KEY, name TEXT, photo BLOB)"
            )
            db.execute(
                "INSERT INTO people VALUES (1, 'Test child', ?)",
                (b"jpeg-test" * 1000,),
            )
            db.commit()

    def names(self, database: Path) -> list[str]:
        with closing(sqlite3.connect(database)) as db:
            return [row[0] for row in db.execute("SELECT name FROM people ORDER BY id")]

    def export(self) -> tuple[Path, Path]:
        snapshot = manual_backup(self.database)
        target = self.root / "backup.cckb"
        encrypt_backup(snapshot, target, PASSWORD)
        return snapshot, target

    def test_online_manual_snapshot_excludes_uncommitted_writes(self) -> None:
        with closing(sqlite3.connect(self.database)) as live:
            live.execute("INSERT INTO people VALUES (2, 'Pending', NULL)")
            snapshot = manual_backup(self.database)
            self.assertEqual(self.names(snapshot), ["Test child"])
            live.commit()
            self.assertEqual(self.names(self.database), ["Test child", "Pending"])
        self.assertEqual(snapshot.parent, self.data / "backups" / "manual")

    def test_roundtrip_including_binary_photo(self) -> None:
        snapshot, target = self.export()
        self.assertNotIn(b"SQLite format 3", target.read_bytes())
        self.assertNotIn(b"Test child", target.read_bytes())
        restored = self.data / "decoded.db"
        decrypt_backup(target, restored, PASSWORD)
        self.assertEqual(snapshot.read_bytes(), restored.read_bytes())
        validate_snapshot(restored)
        with closing(sqlite3.connect(restored)) as db:
            self.assertEqual(
                db.execute("SELECT photo FROM people").fetchone()[0],
                b"jpeg-test" * 1000,
            )

    def test_wrong_password_and_tampering_leave_no_plaintext(self) -> None:
        _, target = self.export()
        stage = self.data / "candidate.db"
        with self.assertRaises(ValueError):
            decrypt_backup(target, stage, "incorrect-long-password")
        self.assertFalse(stage.exists())
        content = bytearray(target.read_bytes())
        for label, offset in (("header", 10), ("ciphertext", 100), ("tag", -1)):
            with self.subTest(label=label):
                corrupted = bytearray(content)
                corrupted[offset] ^= 1
                target.write_bytes(corrupted)
                with self.assertRaises(ValueError):
                    decrypt_backup(target, stage, PASSWORD)
                self.assertFalse(stage.exists())
        target.write_bytes(content[:-1])
        with self.assertRaises(ValueError):
            decrypt_backup(target, stage, PASSWORD)
        self.assertFalse(stage.exists())

    def test_existing_export_is_never_overwritten(self) -> None:
        snapshot, target = self.export()
        original = target.read_bytes()
        with self.assertRaises(FileExistsError):
            encrypt_backup(snapshot, target, PASSWORD)
        self.assertEqual(target.read_bytes(), original)
        self.assertFalse(list(self.root.glob(".cck-export-*")))

    def test_cleartext_external_restore_refused(self) -> None:
        snapshot = manual_backup(self.database)
        external = self.root / "raw.db"
        external.write_bytes(snapshot.read_bytes())
        with self.assertRaises(ValueError):
            with verified_restore_source(
                self.database, external, None, validate_snapshot
            ):
                self.fail("External raw file accepted.")
        self.assertEqual(self.names(self.database), ["Test child"])

    def test_restore_and_rollback_preserve_safety_checkpoint(self) -> None:
        snapshot, encrypted = self.export()
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("UPDATE people SET name = 'Updated'")
            db.commit()
        with verified_restore_source(
            self.database, encrypted, PASSWORD, validate_snapshot
        ) as candidate:
            self.assertEqual(self.names(candidate), ["Test child"])
            checkpoint = safety_backup(self.database, validate_snapshot)
            self.assertEqual(self.names(checkpoint), ["Updated"])
            replace_offline(self.database, candidate)
        self.assertEqual(self.names(self.database), ["Test child"])
        recover_offline(self.database, checkpoint, validate_snapshot)
        self.assertEqual(self.names(self.database), ["Updated"])
        self.assertEqual(self.names(checkpoint), ["Updated"])
        self.assertEqual(self.names(snapshot), ["Test child"])

    def test_local_automatic_snapshot_and_validator_refusal(self) -> None:
        snapshot = manual_backup(self.database)

        def reject(path: Path) -> None:
            raise ValueError("Incorrect schema.")

        with self.assertRaisesRegex(ValueError, "Incorrect schema"):
            with verified_restore_source(self.database, snapshot, None, reject):
                self.fail("Incorrect schema accepted.")
        self.assertFalse(list(self.data.glob(".restore-*")))
        with verified_restore_source(
            self.database, snapshot, None, validate_snapshot
        ) as candidate:
            self.assertEqual(self.names(candidate), ["Test child"])

    def test_session_key_rotation_does_not_touch_database(self) -> None:
        key = self.data / "jwt_secret.key"
        key.write_text("a" * 48)
        old = key.read_bytes()
        rotate_session_key(key)
        self.assertGreaterEqual(len(key.read_bytes()), 32)
        self.assertNotEqual(key.read_bytes(), old)
        self.assertEqual(self.names(self.database), ["Test child"])

    def test_integrity_validation_rejects_corrupt_file(self) -> None:
        bad = self.data / "invalid.db"
        bad.write_bytes(b"bad sqlite file")
        with self.assertRaises((ValueError, sqlite3.DatabaseError)):
            validate_snapshot(bad)


if __name__ == "__main__":
    unittest.main()
