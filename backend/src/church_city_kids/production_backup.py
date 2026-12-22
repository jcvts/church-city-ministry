"""Production database backups. No API access or environment setup at import."""

from __future__ import annotations

import os
import secrets
import sqlite3
import struct
import tempfile
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from church_city_kids.infrastructure.persistence.database_backup import (
    backup_sqlite_database,
    create_timestamped_backup,
    restore_sqlite_database,
)

# Versioned authenticated file format: magic, random salt, nonce, byte count,
# ciphertext and 16-byte GCM tag. The entire header is authenticated.
MAGIC = b"CCKBAK01"
HEADER = struct.Struct(">8s16s12sQ")
TAG_SIZE = 16
CHUNK = 1024 * 1024
MAX_BYTES = 8 * 1024**3
ITERATIONS = 600_000
Validator = Callable[[Path], None]


def validate_snapshot(path: Path) -> None:
    if not path.is_file() or path.is_symlink():
        raise ValueError("Backup file not found or invalid.")
    if not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("Invalid backup size.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA journal_mode").fetchone() != ("delete",):
            raise ValueError("Backup must be a standalone SQLite snapshot.")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Backup failed SQLite integrity check.")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Backup contains inconsistent relationships.")


def manual_backup(database: Path, validator: Validator = validate_snapshot) -> Path:
    # Manual and safety checkpoints are not part of automatic retention.
    directory = database.parent / "backups" / "manual"
    path = create_timestamped_backup(database, directory, datetime.now())
    try:
        validator(path)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path


def _derive_key(password: str, salt: bytes) -> bytes:
    if not 12 <= len(password) <= 256 or not password.strip():
        raise ValueError("Backup passphrase must have 12 to 256 characters.")
    return PBKDF2HMAC(
        algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS
    ).derive(password.encode("utf-8"))


def _publish_external(temporary: Path, target: Path) -> None:
    # On Windows, rename never replaces an existing destination and works on
    # FAT/exFAT USB drives as well as NTFS. POSIX tests use an exclusive hard link.
    if os.name == "nt":
        temporary.rename(target)
    else:
        os.link(temporary, target)


def encrypt_backup(snapshot: Path, target: Path, password: str) -> None:
    """Only ciphertext is written to external storage; never overwrite a file."""
    if target.suffix.lower() != ".cckb" or not target.is_absolute():
        raise ValueError("Choose an absolute .cckb export path.")
    if target.exists() or target.is_symlink():
        raise FileExistsError("An export with that name already exists.")
    size = snapshot.stat().st_size
    if not 0 < size <= MAX_BYTES:
        raise ValueError("Invalid backup size.")
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    header = HEADER.pack(MAGIC, salt, nonce, size)
    encryptor = Cipher(algorithms.AES(_derive_key(password, salt)), modes.GCM(nonce))
    cipher = encryptor.encryptor()
    cipher.authenticate_additional_data(header)
    fd, name = tempfile.mkstemp(prefix=".cck-export-", suffix=".tmp", dir=target.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as output, snapshot.open("rb") as source:
            output.write(header)
            remaining = size
            while remaining:
                chunk = source.read(min(CHUNK, remaining))
                if not chunk:
                    raise ValueError("Snapshot changed during export.")
                output.write(cipher.update(chunk))
                remaining -= len(chunk)
            if source.read(1):
                raise ValueError("Snapshot changed during export.")
            output.write(cipher.finalize())
            output.write(cipher.tag)
            output.flush()
            os.fsync(output.fileno())
        _publish_external(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def decrypt_backup(source: Path, target: Path, password: str) -> None:
    """Decrypt into a private staging file. Never use bytes before authentication."""
    if source.suffix.lower() != ".cckb":
        raise ValueError("Invalid encrypted backup extension.")
    with source.open("rb") as encrypted:
        header = encrypted.read(HEADER.size)
        if len(header) != HEADER.size:
            raise ValueError("Incomplete encrypted backup.")
        magic, salt, nonce, size = HEADER.unpack(header)
        if magic != MAGIC or not 0 < size <= MAX_BYTES:
            raise ValueError("Unsupported encrypted backup.")
        if os.fstat(encrypted.fileno()).st_size != HEADER.size + size + TAG_SIZE:
            raise ValueError("Encrypted backup has an invalid length.")
        cipher = Cipher(
            algorithms.AES(_derive_key(password, salt)), modes.GCM(nonce)
        ).decryptor()
        cipher.authenticate_additional_data(header)
        # Exclusive creation. Remove partial plaintext on every failed attempt.
        output = target.open("xb")
        try:
            with output:
                remaining = size
                while remaining:
                    chunk = encrypted.read(min(CHUNK, remaining))
                    if not chunk:
                        raise ValueError("Incomplete encrypted backup.")
                    output.write(cipher.update(chunk))
                    remaining -= len(chunk)
                tag = encrypted.read(TAG_SIZE)
                if len(tag) != TAG_SIZE or encrypted.read(1):
                    raise ValueError("Invalid encrypted backup footer.")
                output.write(cipher.finalize_with_tag(tag))
                output.flush()
                os.fsync(output.fileno())
        except BaseException as exc:
            target.unlink(missing_ok=True)
            if isinstance(exc, InvalidTag):
                raise ValueError("Incorrect passphrase or damaged backup.") from None
            raise


@contextmanager
def verified_restore_source(
    database: Path,
    source: Path,
    password: str | None,
    validator: Validator,
) -> Iterator[Path]:
    """Stage a verified, standalone replacement before taking the server offline."""
    with tempfile.TemporaryDirectory(prefix=".restore-", dir=database.parent) as name:
        stage = Path(name) / "candidate.db"
        if source.suffix.lower() == ".cckb":
            if password is None:
                raise ValueError("Passphrase required.")
            decrypt_backup(source, stage, password)
        else:
            # Unencrypted snapshots may only originate in protected local backups.
            backups = (database.parent / "backups").resolve()
            if (
                source.suffix.lower() != ".db"
                or source.is_symlink()
                or not source.resolve().is_relative_to(backups)
                or not source.is_file()
                or any(
                    Path(str(source) + suffix).exists()
                    for suffix in ("-wal", "-shm", "-journal")
                )
            ):
                raise ValueError("Select a protected local backup or .cckb export.")
            restore_sqlite_database(source, stage)
        validator(stage)
        yield stage


def _checkpoint_offline(database: Path) -> None:
    """The caller must already have exclusive ownership of the stopped server."""
    with closing(
        sqlite3.connect(database.resolve().as_uri() + "?mode=rw", uri=True)
    ) as db:
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] != 0:
            raise RuntimeError("Database is busy.")
        if db.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
            raise RuntimeError("Could not close the database journal.")
    for suffix in ("-wal", "-shm", "-journal"):
        if Path(str(database) + suffix).exists():
            raise RuntimeError("Database journal is still present; restore refused.")


def safety_backup(database: Path, validator: Validator) -> Path:
    _checkpoint_offline(database)
    checkpoint = create_timestamped_backup(
        database, database.parent / "backups" / "safety", datetime.now()
    )
    validator(checkpoint)
    return checkpoint


def replace_offline(database: Path, candidate: Path) -> None:
    """Atomically publish only a validated, standalone file on the same volume."""
    _checkpoint_offline(database)
    os.replace(candidate, database)


def recover_offline(database: Path, checkpoint: Path, validator: Validator) -> None:
    # Never consume the recovery checkpoint, even if recovery fails.
    with tempfile.TemporaryDirectory(prefix=".recover-", dir=database.parent) as name:
        path = Path(name) / "previous.db"
        backup_sqlite_database(checkpoint, path)
        validator(path)
        replace_offline(database, path)


def rotate_session_key(key: Path) -> None:
    """Invalidate all old browser sessions on a user-initiated data restoration."""
    fd, name = tempfile.mkstemp(prefix=".jwt-", dir=key.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(secrets.token_urlsafe(48))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, key)
    finally:
        temporary.unlink(missing_ok=True)
