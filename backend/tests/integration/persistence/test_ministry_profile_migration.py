from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


@pytest.mark.parametrize("existing", ["none", "account", "room"])
def test_ministry_profile_migration_distinguishes_new_installations(
    tmp_path: Path, existing: str
) -> None:
    url = f"sqlite:///{tmp_path / 'profile.db'}"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "d924c11a7e53")
    engine = create_engine(url)
    with engine.begin() as connection:
        if existing == "account":
            connection.execute(
                text(
                    "INSERT INTO users (id, username, password_hash, is_active, role) "
                    "VALUES (:id, 'admin', 'test-hash', 1, 'admin')"
                ),
                {"id": uuid4().hex},
            )
        elif existing == "room":
            connection.execute(
                text(
                    "INSERT INTO rooms (id, name, normalized_name, is_active) "
                    "VALUES (:id, 'Sala', 'sala', 1)"
                ),
                {"id": uuid4().hex},
            )
        connection.execute(
            text("UPDATE ministry_settings SET pager_required = 1 WHERE id = 1")
        )

    command.upgrade(config, "head")
    with engine.connect() as connection:
        profile = connection.execute(
            text(
                "SELECT church_name, ministry_name, setup_completed "
                "FROM ministry_profile WHERE id = 1"
            )
        ).one()
        assert tuple(profile) == (
            "Church City Arapiraca",
            "Ministério Kids",
            int(existing != "none"),
        )
        assert connection.execute(
            text("SELECT COUNT(*) FROM users")
        ).scalar_one() == int(existing == "account")
        assert connection.execute(
            text("SELECT COUNT(*) FROM rooms")
        ).scalar_one() == int(existing == "room")
        assert (
            connection.execute(
                text("SELECT pager_required FROM ministry_settings WHERE id = 1")
            ).scalar_one()
            == 1
        )

    # A changed identity/completion must not be silently discarded by downgrade.
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE ministry_profile SET church_name = 'Igreja da Cidade'")
        )
    with pytest.raises(RuntimeError, match="erase ministry configuration"):
        command.downgrade(config, "d924c11a7e53")
    engine.dispose()
