"""Migrate an offline staging snapshot, never the live production database."""

from __future__ import annotations

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from church_city_kids.production import (
    admin_state,
    migration_config,
    require_current_schema,
    require_database_environment,
)
from church_city_kids.production_backup import validate_snapshot


def migrate_snapshot(
    snapshot: Path, ini: Path, *, environment: str = "production"
) -> None:
    """Only forward migrations on a standalone, disposable backup copy."""
    from alembic import command
    from alembic.script import ScriptDirectory
    from sqlalchemy.engine import URL

    snapshot = snapshot.resolve(strict=True)
    # The maintenance coordinator uses this reserved filename in its private
    # transaction directory. Do not accept the production database filename.
    if snapshot.name != "candidate.db":
        raise ValueError("Only an upgrade candidate may be migrated.")
    validate_snapshot(snapshot)
    config = migration_config(ini)
    scripts = ScriptDirectory.from_config(config)
    heads = scripts.get_heads()
    with closing(sqlite3.connect(snapshot.as_uri() + "?mode=ro", uri=True)) as db:
        current = [
            row[0] for row in db.execute("SELECT version_num FROM alembic_version")
        ]
        users = db.execute(
            "SELECT id, username, password_hash, role, is_active FROM users ORDER BY id"
        ).fetchall()
    # The production history is linear. Refuse unknown, branched or newer
    # versions rather than attempting a downgrade or stamping the database.
    if len(current) != 1 or len(heads) != 1:
        raise ValueError("Unsupported migration history.")
    ancestors = {revision.revision for revision in scripts.walk_revisions()}
    if current[0] not in ancestors:
        raise ValueError("The installed schema is not supported by this release.")

    url = URL.create("sqlite", database=str(snapshot)).render_as_string(
        hide_password=False
    )
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    previous = os.environ.get("CHURCH_CITY_KIDS_DB_PATH")
    os.environ["CHURCH_CITY_KIDS_DB_PATH"] = str(snapshot)
    try:
        if current[0] != heads[0]:
            command.upgrade(config, "head")
        require_current_schema(snapshot, ini)
        require_database_environment(snapshot, environment)
        with closing(sqlite3.connect(snapshot)) as db:
            if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] != 0:
                raise ValueError("Migration candidate is busy.")
            if db.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise ValueError("Migration candidate is not standalone.")
            migrated_users = db.execute(
                "SELECT id, username, password_hash, role, is_active FROM users"
                " ORDER BY id"
            ).fetchall()
        validate_snapshot(snapshot)
        if users != migrated_users or not admin_state(snapshot)[1]:
            raise ValueError("Migration altered existing accounts or authorization.")
    finally:
        if previous is None:
            os.environ.pop("CHURCH_CITY_KIDS_DB_PATH", None)
        else:
            os.environ["CHURCH_CITY_KIDS_DB_PATH"] = previous


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--alembic-config", required=True, type=Path)
    args = parser.parse_args()
    migrate_snapshot(args.candidate, args.alembic_config)


if __name__ == "__main__":
    main()
