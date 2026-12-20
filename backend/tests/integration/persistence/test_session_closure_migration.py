from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.database import create_sqlite_engine
from church_city_kids.infrastructure.persistence.models import (
    RoomModel,
    ServiceModel,
    SessionClosureEventModel,
    SessionModel,
    UserModel,
)


def test_closure_migration_preserves_legacy_state_and_audit(tmp_path: Path) -> None:
    db_path = tmp_path / "session_audit.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(config, "aa82bc10f6d4")
    engine = create_sqlite_engine(db_path)
    service_id, room_id, session_id, user_id = (uuid4(), uuid4(), uuid4(), uuid4())
    with Session(engine) as db:
        db.add_all(
            [
                ServiceModel(
                    id=service_id,
                    name="Culto",
                    starts_at=datetime(2026, 12, 20, 10),
                ),
                RoomModel(
                    id=room_id,
                    name="Sala",
                    is_active=True,
                    min_age_years=3,
                    max_age_years=5,
                ),
                UserModel(
                    id=user_id,
                    username="operador",
                    password_hash="test-hash",
                    role="volunteer",
                    is_active=True,
                ),
            ]
        )
        db.flush()
        db.add(
            SessionModel(
                id=session_id,
                service_id=service_id,
                room_id=room_id,
                name="Sala",
                min_age_years=3,
                max_age_years=5,
                status="closed",
            )
        )
        db.commit()
    engine.dispose()

    command.upgrade(config, "d924c11a7e53")
    engine = create_sqlite_engine(db_path)
    with Session(engine) as db:
        old = db.get(SessionModel, session_id)
        assert old is not None and old.status == "closed"
        assert db.scalars(select(SessionClosureEventModel)).all() == []
        event = SessionClosureEventModel(
            id=uuid4(),
            session_id=session_id,
            action="reopened",
            occurred_at=datetime(2026, 12, 20, 14),
            user_id=user_id,
            username="operador",
            reason="Fechamento indevido",
        )
        db.add(event)
        old.status = "open"
        db.commit()
    engine.dispose()
    with pytest.raises(RuntimeError, match="erase session closure history"):
        command.downgrade(config, "aa82bc10f6d4")
