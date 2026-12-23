"""Portable failure injection for the actual upgrade state machine."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, nullcontext
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import windows_upgrade as upgrade
from windows_runtime import UpgradeBoundary


class Operations:
    def __init__(self, app, data):
        self.app, self.data = app, data
        self.paused = False
        self.fail_health_once = False
        self.fail_migration = False
        self.fail_pause = False
        self.health_calls = 0

    def pause(self):
        if self.fail_pause:
            raise RuntimeError("pause failure")
        self.paused = True

    def server_lock(self):
        assert self.paused
        return nullcontext()

    def inspect(self):
        with closing(sqlite3.connect(self.data / "church_city_kids.db")) as db:
            version = db.execute("SELECT revision FROM schema_version").fetchone()[0]
        assert version == int(upgrade.metadata(self.app)[0][-1])

    def migrate(self, candidate):
        with closing(sqlite3.connect(candidate)) as db:
            db.execute("UPDATE schema_version SET revision = 1")
            db.commit()
        if self.fail_migration:
            raise RuntimeError("migration failure")

    def protect(self):
        assert self.paused

    def resume(self):
        self.paused = False

    def health(self):
        self.health_calls += 1
        assert not self.paused
        self.inspect()
        if self.fail_health_once:
            self.fail_health_once = False
            raise RuntimeError("health failure")


class TransactionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / "installed"
        self.payload = self.root / "payload"
        self.data = self.root / "data"
        self.data.mkdir()
        for directory, version, commit in (
            (self.app, "0.1.0", "a" * 40),
            (self.payload, "0.1.1", "b" * 40),
        ):
            for name in upgrade.DIRECTORIES:
                (directory / name).mkdir(parents=True)
                (directory / name / "identity.txt").write_text(commit)
            for name in ("README.md", "INSTALLER.md", "runtime/python.exe",
                         "runtime/pythonw.exe", "app/alembic.ini",
                         "tools/windows_runtime.py", "tools/windows_task.ps1",
                         "frontend/index.html"):
                (directory / name).write_text(commit)
            (directory / "build.json").write_text(json.dumps(
                {"deployment_version": version, "commit": commit}
            ))
        (self.app / "network-settings.json").write_text("private network")
        (self.app / "unins000.exe").write_text("uninstaller")
        (self.app / "runtime" / "obsolete.dll").write_text("legacy only")
        (self.data / "jwt_secret.key").write_text("unchanged")
        self.db = self.data / "church_city_kids.db"
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE schema_version (revision INT)")
            db.execute("INSERT INTO schema_version VALUES (0)")
            db.execute("CREATE TABLE children (name TEXT, photo BLOB)")
            db.execute("INSERT INTO children VALUES (?, ?)", ("Test child", b"photo"))
            db.commit()
        self.ops = Operations(self.app, self.data)
        self.tx = upgrade.Upgrade(self.app, self.data, self.payload, self.ops)

    def assert_version(self, version):
        self.ops.inspect()
        self.assertEqual(upgrade.metadata(self.app)[0], (0, 1, version))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT * FROM children").fetchall(),
                             [("Test child", b"photo")])
        self.assertEqual((self.data / "jwt_secret.key").read_text(), "unchanged")
        self.assertEqual((self.app / "network-settings.json").read_text(), "private network")
        self.assertEqual((self.app / "unins000.exe").read_text(), "uninstaller")
        self.assertEqual((self.app / "runtime" / "obsolete.dll").exists(), version == 0)

    def test_success(self):
        self.assertEqual(self.tx.update(), "updated")
        self.assert_version(1)
        self.assertFalse(self.tx.pending.exists())
        self.assertTrue((self.tx.previous / "runtime" / "obsolete.dll").exists())
        self.assertEqual(len(list(self.data.glob("backups/upgrade/*/previous.db"))), 1)

    def test_migration_failure(self):
        self.ops.fail_migration = True
        with self.assertRaisesRegex(RuntimeError, "migration failure"):
            self.tx.update()
        self.assert_version(0)
        self.assertFalse(self.tx.pending.exists())
        self.assertFalse(self.ops.paused)

    def test_health_failure_rolls_back_after_switch(self):
        self.ops.fail_health_once = True
        with self.assertRaisesRegex(RuntimeError, "health failure"):
            self.tx.update()
        self.assert_version(0)
        self.assertFalse(self.tx.pending.exists())
        self.assertFalse(self.ops.paused)

    def test_interruption_mid_switch_then_retry(self):
        original = upgrade.move
        def interrupted(source, destination):
            if source == self.tx.incoming / "frontend":
                raise KeyboardInterrupt("lost process")
            original(source, destination)
        with patch.object(upgrade, "move", side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.tx.update()
        self.assertTrue(self.tx.pending.exists())
        self.assertTrue(self.ops.paused)
        self.assertEqual(self.tx.update(), "recovered")
        self.assert_version(0)
        self.assertEqual(self.tx.update(), "updated")
        self.assert_version(1)

    def test_interruption_after_trial_start(self):
        with patch.object(self.ops, "health", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.tx.update()
        self.assertTrue(self.tx.pending.exists())
        self.assertEqual(self.tx.update(), "recovered")
        self.assert_version(0)

    def test_interruption_after_rollback_restart_does_not_rewind_again(self):
        self.ops.fail_health_once = True
        original = self.tx.finish
        def interrupted(record, result):
            if result == "rolled-back":
                raise KeyboardInterrupt("lost process")
            original(record, result)
        with patch.object(self.tx, "finish", side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.tx.update()
        self.assertEqual(self.tx.journal()["phase"], "restored")
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE children SET name = 'New after recovery'")
            db.commit()
        self.assertEqual(self.tx.update(), "recovered")
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT name FROM children").fetchone(),
                             ("New after recovery",))

    def test_failed_pause_preserves_db_and_recovery_marker(self):
        self.ops.fail_pause = True
        with self.assertRaises(RuntimeError):
            self.tx.update()
        self.assert_version(0)
        self.assertTrue(self.tx.pending.exists())
        self.ops.fail_pause = False
        self.assertEqual(self.tx.update(), "recovered")
        self.assert_version(0)

    def test_missing_payload_refused_before_pause(self):
        (self.payload / "runtime" / "python.exe").unlink()
        with self.assertRaises(ValueError):
            self.tx.update()
        self.assert_version(0)
        self.assertFalse(self.ops.paused)
        self.assertFalse(self.tx.pending.exists())

    def test_downgrade_or_ambiguous_version_refused(self):
        for version in ("0.0.9", "0.1.0"):
            with self.subTest(version=version):
                (self.payload / "build.json").write_text(json.dumps(
                    {"deployment_version": version, "commit": "b" * 40}
                ))
                with self.assertRaises(ValueError):
                    self.tx.update()
                self.assert_version(0)
                self.assertFalse(self.tx.pending.exists())


class GateTests(unittest.TestCase):
    def test_health_and_lifespan_only_while_pending(self):
        with tempfile.TemporaryDirectory() as temporary:
            marker = Path(temporary) / "pending.json"
            async def app(scope, receive, send):
                await send({"type": "http.response.start", "status": 200, "headers": []})
            gate = UpgradeBoundary(app, marker)
            async def request(path, method="GET"):
                sent = []
                async def send(message):
                    sent.append(message)
                async def receive():
                    return {"type": "http.request"}
                await gate({"type": "http", "path": path, "method": method}, receive, send)
                return sent[0]["status"]
            marker.touch()
            self.assertEqual(asyncio.run(request("/health")), 200)
            self.assertEqual(asyncio.run(request("/api/check-ins", "POST")), 503)
            self.assertEqual(asyncio.run(request("/")), 503)
            marker.unlink()
            self.assertEqual(asyncio.run(request("/api/check-ins", "POST")), 200)


if __name__ == "__main__":
    logging = __import__("logging")
    logging.disable(logging.CRITICAL)
    unittest.main()
