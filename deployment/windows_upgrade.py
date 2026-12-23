"""Transactional offline upgrade, executed by the NEW isolated runtime.

The installed runtime is never responsible for replacing itself. All paths for
a real operation are fixed, and the transaction journal is outside the app tree.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import uuid
from pathlib import Path

# The embeddable interpreter only includes its configured paths. This is the
# trusted tools directory extracted from the installer, not the working folder.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import windows_runtime as runtime

MANAGED = (
    "app", "frontend", "licenses", "runtime", "tools",
    "build.json", "README.md", "INSTALLER.md",
)
DIRECTORIES = frozenset(MANAGED[:5])
JOURNAL_DIR = "ChurchCityKids-upgrade"
PENDING = "pending.json"
TERMINAL = "completed.json"
PHASES = {"preparing", "switching", "restored"}


def no_reparse(path: Path) -> None:
    """Reject symbolic links and Windows junctions, including ancestors."""
    for item in (path, *path.parents):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Reparse point refused: {item}")


def check_tree(path: Path) -> None:
    no_reparse(path)
    if path.is_dir():
        for parent, directories, files in os.walk(path, followlinks=False):
            for name in directories + files:
                node = Path(parent) / name
                info = node.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                    raise ValueError(f"Reparse point refused: {node}")


def metadata(root: Path) -> tuple[tuple[int, ...], str]:
    path = root / "build.json"
    no_reparse(path)
    meta = json.loads(path.read_text(encoding="utf-8"))
    version = meta.get("deployment_version", "0.1.0")
    commit = meta.get("commit")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid deployment version.")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid build identity.")
    return tuple(int(part) for part in version.split(".")), commit


def validate_tree(root: Path) -> None:
    no_reparse(root)
    for name in MANAGED:
        path = root / name
        if not (path.is_dir() if name in DIRECTORIES else path.is_file()):
            raise ValueError(f"Incomplete runtime: {name}")
        check_tree(path)
    metadata(root)
    for name in (
        "runtime/python.exe", "runtime/pythonw.exe",
        "tools/windows_runtime.py", "tools/windows_task.ps1",
        "app/alembic.ini", "frontend/index.html",
    ):
        if not (root / name).is_file():
            raise ValueError(f"Incomplete runtime: {name}")


def move(source: Path, destination: Path) -> None:
    """Same-volume rename. Flush the move on Windows for recovery metadata."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        function = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        function.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        function.restype = wintypes.BOOL
        # REPLACE_EXISTING | WRITE_THROUGH. Directory destinations are absent.
        if not function(str(source), str(destination), 0x1 | 0x8):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        os.replace(source, destination)


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    no_reparse(temporary)
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    move(temporary, path)


def remove_tree(path: Path) -> None:
    if path.exists():
        check_tree(path)
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()


class Upgrade:
    """Filesystem and database transaction; Windows operations are injectable."""

    def __init__(self, app: Path, data: Path, payload: Path, operations):
        self.app, self.data, self.payload = app, data, payload
        self.ops = operations
        self.root = app.parent / JOURNAL_DIR
        self.pending = self.root / PENDING
        self.previous = self.root / "previous"
        self.incoming = self.root / "incoming"
        self.database = data / "church_city_kids.db"

    def journal(self) -> dict:
        no_reparse(self.pending)
        record = json.loads(self.pending.read_text(encoding="utf-8"))
        if (
            set(record) != {"format", "id", "phase", "old", "new"}
            or record["format"] != 1
            or record["phase"] not in PHASES
            or not isinstance(record["id"], str)
            or not re.fullmatch(r"[0-9a-f]{32}", record["id"])
            or not all(
                isinstance(record[key], str) and re.fullmatch(r"[0-9a-f]{40}", record[key])
                for key in ("old", "new")
            )
        ):
            raise ValueError("Invalid maintenance journal; manual recovery required.")
        return record

    def workspace(self, record: dict) -> Path:
        result = self.data / "backups" / "upgrade" / record["id"]
        no_reparse(result)
        return result

    def mark(self, record: dict, phase: str) -> dict:
        record = {**record, "phase": phase}
        write_json(self.pending, record)
        return record

    def finish(self, record: dict, result: str) -> None:
        # The presence of pending.json blocks client traffic during verification.
        # Commit is its durable rename, after the new server is healthy.
        write_json(self.root / TERMINAL, {**record, "result": result})
        move(self.pending, self.root / "last-transaction.json")

    def recover(self) -> None:
        """Recover an interrupted or failed update. Idempotent across crashes."""
        from church_city_kids.production_backup import recover_offline, validate_snapshot

        record = self.journal()
        self.ops.pause()
        with self.ops.server_lock():
            if record["phase"] == "switching":
                checkpoint = self.workspace(record) / "previous.db"
                no_reparse(checkpoint)
                no_reparse(self.database)
                validate_snapshot(checkpoint)
                recover_offline(self.database, checkpoint, validate_snapshot)
                # Entries not moved to previous are still the original entries.
                # Moving an entry back consumes it: recovery can be retried
                # safely at any intermediate step.
                for name in MANAGED:
                    old = self.previous / name
                    live = self.app / name
                    if old.exists():
                        check_tree(old)
                        remove_tree(live)
                        move(old, live)
                self.ops.protect()
            validate_tree(self.app)
            if metadata(self.app)[1] != record["old"]:
                raise ValueError("Cannot identify the recovered release.")
            self.ops.inspect()
            # Before exposing the restored server (including legacy releases
            # with no HTTP gate), persist that DB restoration is complete.
            # A later retry must never restore the old snapshot again.
            record = self.mark(record, "restored")
        self.ops.resume()
        self.ops.health()
        self.finish(record, "rolled-back")

    def update(self) -> str:
        from church_city_kids.infrastructure.persistence.database_backup import (
            backup_sqlite_database,
        )
        from church_city_kids.production_backup import (
            _checkpoint_offline, validate_snapshot,
        )

        for path in (self.app, self.data, self.payload, self.root):
            no_reparse(path)
        if self.pending.exists():
            logging.warning("Interrupted upgrade detected; recovering before retry.")
            self.recover()
            # The user explicitly reruns the installer to retry after recovery.
            return "recovered"

        validate_tree(self.app)
        validate_tree(self.payload)
        no_reparse(self.database)
        # Leave space for checkpoint, candidate, and recovery publication.
        if shutil.disk_usage(self.data).free < 4 * self.database.stat().st_size + 64 * 1024**2:
            raise ValueError("Insufficient free space for safe migration and recovery.")
        old_version, old_commit = metadata(self.app)
        new_version, new_commit = metadata(self.payload)
        if new_version < old_version or (
            new_version == old_version and new_commit != old_commit
        ):
            raise ValueError("Downgrade or ambiguous release version refused.")
        self.ops.inspect()
        # No live changes while staging. Keep at most the previous binary
        # release, but do not prune data backups or their history.
        self.root.mkdir(exist_ok=True)
        remove_tree(self.incoming)
        remove_tree(self.previous)
        self.previous.mkdir()
        self.incoming.mkdir()
        for name in MANAGED:
            source = self.payload / name
            target = self.incoming / name
            if name in DIRECTORIES:
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        validate_tree(self.incoming)

        record = {
            "format": 1, "id": uuid.uuid4().hex, "phase": "preparing",
            "old": old_commit, "new": new_commit,
        }
        workspace = self.workspace(record)
        workspace.mkdir(parents=True, exist_ok=False)
        checkpoint = workspace / "previous.db"
        candidate = workspace / "candidate.db"
        # The server may be running until the journal is safely persisted.
        record = self.mark(record, "preparing")
        try:
            self.ops.pause()
            with self.ops.server_lock():
                _checkpoint_offline(self.database)
                backup_sqlite_database(self.database, checkpoint)
                validate_snapshot(checkpoint)
                # The old runtime validates the exact current schema and active
                # administrator before any live database or binary replacement.
                self.ops.inspect()
                backup_sqlite_database(checkpoint, candidate)
                self.ops.migrate(candidate)
                validate_snapshot(candidate)
                # This fence must precede *every* live replacement.
                record = self.mark(record, "switching")
                for name in MANAGED:
                    move(self.app / name, self.previous / name)
                    move(self.incoming / name, self.app / name)
                _checkpoint_offline(self.database)
                with candidate.open("r+b") as stream:
                    os.fsync(stream.fileno())
                move(candidate, self.database)
                self.ops.protect()
                self.ops.inspect()
            # New server accepts health checks only until commit. This avoids
            # taking away successful check-ins if the process crashes now.
            self.ops.resume()
            self.ops.health()
            self.finish(record, "updated")
        except Exception:
            logging.exception("Upgrade failed; attempting recovery.")
            # If commit already occurred, never restore the pre-upgrade DB.
            if self.pending.exists():
                try:
                    self.recover()
                except Exception:
                    logging.exception("Recovery failed; preserving journal and backups.")
                    try:
                        self.ops.pause()
                    except Exception:
                        logging.exception("Could not confirm stopped server.")
                    raise RuntimeError("Recovery incomplete. Do not start or uninstall; request support.") from None
            raise
        finally:
            # Partial candidates are private and never promoted after failure.
            # Keep the checkpoint and journal for diagnosis/recovery.
            if not self.pending.exists():
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    logging.warning("Could not clear private candidate; preserved for cleanup.")
        return "updated"


class WindowsOperations:
    def __init__(self, app: Path, data: Path, payload: Path):
        self.app, self.data, self.payload = app, data, payload

    def pause(self):
        runtime.task("pause", self.data, app_dir=self.app)

    def resume(self):
        from church_city_kids.production_network import load_settings
        settings = load_settings(self.app)
        runtime.port_free(settings.host, settings.port)
        runtime.task("resume", self.data, app_dir=self.app)

    def protect(self):
        runtime.task("protect-live", self.data, app_dir=self.app)

    def server_lock(self):
        return runtime.file_lock(self.data / "server.lock")

    def inspect(self):
        subprocess.run(
            [str(self.app / "runtime" / "python.exe"), "-B",
             str(self.app / "tools" / "windows_runtime.py"), "inspect",
             "--data-dir", str(self.data)],
            cwd=self.payload, check=True, timeout=90,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def migrate(self, candidate):
        subprocess.run(
            [str(self.payload / "runtime" / "python.exe"), "-B", "-m",
             "church_city_kids.production_upgrade", "--candidate", str(candidate),
             "--alembic-config", str(self.payload / "app" / "alembic.ini")],
            cwd=self.payload, check=True, timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def health(self):
        from church_city_kids.production_network import load_settings
        runtime.wait_healthy(settings=load_settings(self.app), app_dir=self.app)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-dir", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "win32":
        raise RuntimeError("Windows installation required.")
    app, data = args.app_dir.absolute(), args.data_dir.absolute()
    payload = Path(__file__).resolve().parents[1]
    runtime.require_admin(data)
    if app != Path(os.environ["ProgramFiles"]) / "ChurchCityKids":
        raise ValueError("Unexpected production application directory.")
    for path in (app, data, payload, app.parent / JOURNAL_DIR):
        no_reparse(path)
    if not app.is_dir() or not data.is_dir() or payload == app:
        raise ValueError("Existing installation and independent payload required.")
    from church_city_kids.production import KEY_NAME
    if not (app / "unins000.exe").is_file() or not (data / KEY_NAME).is_file():
        raise ValueError("Existing installation is incomplete; data preserved.")
    logs = data / "logs"
    no_reparse(logs)
    logs.mkdir(exist_ok=True)
    no_reparse(logs / "upgrade.log")
    no_reparse(data / "network-config.lock")
    no_reparse(data / "server.lock")
    logging.basicConfig(
        filename=logs / "upgrade.log", encoding="utf-8", level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        # Share the lock used for backup, network configuration and uninstall.
        with runtime.file_lock(data / "network-config.lock"):
            result = Upgrade(app, data, payload, WindowsOperations(app, data, payload)).update()
        if result == "recovered":
            logging.info("Previous version recovered; rerun installer to update.")
            return 2
        logging.info("Upgrade committed.")
        return 0
    except Exception:
        logging.exception("Upgrade not completed.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
