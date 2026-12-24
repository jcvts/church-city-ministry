"""Explicit, local-only production entry point for an installed application.

No API import, global engine, data creation or migration happens at import time.
Existing databases must already be at the packaged migration head; safe
upgrades of existing installations are a separate maintenance operation.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sqlite3
import sys
import tempfile
import warnings
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from alembic.config import Config

DATABASE_NAME = "church_city_kids.db"
KEY_NAME = "jwt_secret.key"
APP_ROOT = Path(__file__).resolve().parents[2]


def configure_database(data_dir: Path) -> Path:
    """Select the database before any module that creates a global engine."""
    if not data_dir.is_absolute():
        raise ValueError("Data directory must be absolute.")
    data_dir = data_dir.resolve()
    if data_dir.is_relative_to(APP_ROOT.parent):
        raise ValueError("Data must be kept outside the application directory.")
    database = data_dir / DATABASE_NAME
    if database.is_symlink() or (data_dir / KEY_NAME).is_symlink():
        raise ValueError("Database and secret must not be symbolic links.")
    os.environ["CHURCH_CITY_KIDS_DB_PATH"] = str(database)
    # Installed mode uses its own persistent key, never an inherited dev key.
    os.environ.pop("CHURCH_CITY_JWT_SECRET_KEY", None)
    return database


def migration_config(alembic_ini: Path) -> Config:
    from alembic.config import Config

    ini = alembic_ini.resolve(strict=True)
    config = Config(str(ini))
    config.set_main_option(
        "script_location", str(ini.parent / "migrations").replace("%", "%%")
    )
    # Do not import from an arbitrary working directory at deployment time.
    config.set_main_option("prepend_sys_path", str(APP_ROOT / "src").replace("%", "%%"))
    return config


def require_current_schema(database: Path, alembic_ini: Path) -> None:
    if not database.is_file():
        raise ValueError("Database not found. Run prepare first.")

    from alembic.script import ScriptDirectory

    expected = set(
        ScriptDirectory.from_config(migration_config(alembic_ini)).get_heads()
    )
    if not expected:
        raise ValueError("No packaged migrations found.")
    try:
        with closing(
            sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
        ) as connection:
            actual = {
                row[0]
                for row in connection.execute("SELECT version_num FROM alembic_version")
            }
    except sqlite3.Error as exc:
        raise ValueError("Cannot read the existing database schema.") from exc
    if actual != expected:
        raise ValueError(
            "Database schema differs from this release. "
            "Use the controlled backup/upgrade procedure; no migration was run."
        )


def require_database_environment(database: Path, expected: str) -> None:
    """Fail closed on a mismatched, missing, or unrecognized environment marker."""
    if expected not in ("production", "demo"):
        raise ValueError("Unknown deployment environment.")
    try:
        with closing(
            sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
        ) as connection:
            rows = connection.execute(
                "SELECT environment FROM ministry_profile WHERE id = 1"
            ).fetchall()
    except sqlite3.Error as exc:
        raise ValueError("Database environment could not be verified.") from exc
    if rows != [(expected,)]:
        raise ValueError("Database belongs to another environment.")


def require_key(database: Path) -> None:
    from church_city_kids.infrastructure.security.config import (
        get_jwt_secret_key_from_file,
    )

    path = database.parent / KEY_NAME
    if not path.is_file():
        raise ValueError("Persistent JWT key is missing. Restore it before continuing.")
    get_jwt_secret_key_from_file(path)


def prepare_database(data_dir: Path, alembic_ini: Path) -> bool:
    """Create a new database at head, or verify an already prepared database."""
    database = configure_database(data_dir)
    if database.exists():
        require_current_schema(database, alembic_ini)
        require_database_environment(database, "production")
        require_key(database)
        return False
    if (database.parent / KEY_NAME).exists() or (database.parent / "backups").exists():
        raise ValueError(
            "Database missing but existing key/backups detected. "
            "Restore the installation instead of creating a new database."
        )

    from alembic import command
    from sqlalchemy.engine import URL

    from church_city_kids.infrastructure.security.config import (
        initialize_jwt_secret_key,
    )

    # Run migrations against a temporary sibling. A failure cannot leave a
    # partially migrated live database. Hard-link publication never overwrites
    # an existing destination and works on the required local NTFS volume.
    config = migration_config(alembic_ini)
    database.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".initial-", dir=database.parent
    ) as temporary:
        staged = Path(temporary) / DATABASE_NAME
        url = URL.create("sqlite", database=str(staged)).render_as_string(
            hide_password=False
        )
        config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
        os.environ["CHURCH_CITY_KIDS_DB_PATH"] = str(staged)
        try:
            command.upgrade(config, "head")
            require_current_schema(staged, alembic_ini)
            require_database_environment(staged, "production")
            with closing(
                sqlite3.connect(staged.as_uri() + "?mode=ro", uri=True)
            ) as connection:
                if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ValueError("New database failed its integrity check.")
        finally:
            os.environ["CHURCH_CITY_KIDS_DB_PATH"] = str(database)
        os.link(staged, database)

    initialize_jwt_secret_key()
    return True


def admin_state(database: Path) -> tuple[bool, bool]:
    """Return (any administrator, any active administrator), read-only."""
    with closing(
        sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
    ) as connection:
        row = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(CASE WHEN is_active THEN 1 ELSE 0 END), 0)"
            " FROM users WHERE role = ?",
            ("admin",),
        ).fetchone()
    if row is None:
        raise ValueError("Cannot inspect administrators.")
    return bool(row[0]), bool(row[1])


def bootstrap_initial_admin(
    data_dir: Path, alembic_ini: Path, username: str, password: str
) -> bool:
    """Reuse the domain bootstrap function; never reset existing credentials."""
    from sqlalchemy.orm import Session

    from church_city_kids.bootstrap_admin import bootstrap_admin
    from church_city_kids.infrastructure.persistence.database import (
        create_sqlite_engine,
    )

    database = configure_database(data_dir)
    require_current_schema(database, alembic_ini)
    require_database_environment(database, "production")
    require_key(database)
    engine = create_sqlite_engine(database)
    try:
        with Session(engine) as session:
            return bootstrap_admin(session, username, password)
    finally:
        engine.dispose()


def bootstrap_interactive(data_dir: Path, alembic_ini: Path) -> None:
    database = configure_database(data_dir)
    require_current_schema(database, alembic_ini)
    require_database_environment(database, "production")
    require_key(database)
    exists, active = admin_state(database)
    if exists:
        if not active:
            raise ValueError("Existing administrator is inactive; contact support.")
        print("Existing administrator preserved.")
        return

    username = input("Administrator username: ").strip()
    # Do not fall back to an echoed password on a non-interactive terminal.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("Password (minimum 12 characters): ")
        confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        raise ValueError("Passwords do not match.")
    created = bootstrap_initial_admin(data_dir, alembic_ini, username, password)
    print("Administrator created." if created else "Existing administrator preserved.")


def require_ready(data_dir: Path, alembic_ini: Path, frontend_dir: Path) -> Path:
    from church_city_kids.production_frontend import validate_frontend

    frontend = validate_frontend(frontend_dir)
    database = configure_database(data_dir)
    if database.parent.is_relative_to(frontend) or frontend.is_relative_to(
        database.parent
    ):
        raise ValueError("Frontend and data directories must be separate.")
    require_current_schema(database, alembic_ini)
    require_database_environment(database, "production")
    require_key(database)
    if not admin_state(database)[1]:
        raise ValueError("No active administrator. Run bootstrap-admin first.")
    return frontend


def serve(data_dir: Path, alembic_ini: Path, frontend_dir: Path, port: int) -> None:
    import uvicorn

    from church_city_kids.production_frontend import ProductionFrontend

    frontend = require_ready(data_dir, alembic_ini, frontend_dir)
    # Import only after setting the selected database and validating readiness.
    from church_city_kids.api.main import app

    uvicorn.run(
        ProductionFrontend(app, frontend),
        host="127.0.0.1",
        port=port,
        workers=1,
        reload=False,
        proxy_headers=False,
        lifespan="on",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("prepare", "bootstrap-admin", "check", "serve")
    )
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--alembic-config", type=Path, default=APP_ROOT / "alembic.ini")
    parser.add_argument("--frontend-dir", type=Path)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    if args.action in {"check", "serve"} and args.frontend_dir is None:
        parser.error("--frontend-dir is required for check and serve.")

    try:
        if args.action == "prepare":
            created = prepare_database(args.data_dir, args.alembic_config)
            print(
                "New database created." if created else "Existing database preserved."
            )
        elif args.action == "bootstrap-admin":
            bootstrap_interactive(args.data_dir, args.alembic_config)
        elif args.action == "check":
            require_ready(args.data_dir, args.alembic_config, args.frontend_dir)
            print("Application files, schema, key and administrator are ready.")
        else:
            serve(args.data_dir, args.alembic_config, args.frontend_dir, args.port)
    except (
        ValueError,
        OSError,
        sqlite3.Error,
        getpass.GetPassWarning,
        EOFError,
    ) as exc:
        print(f"Setup failed: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
