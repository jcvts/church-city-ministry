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
    SessionModel,
    VolunteerAssignmentModel,
    VolunteerModel,
    VolunteerParticipationModel,
)


def test_volunteer_schedule_migration_preserves_legacy_assignments(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "volunteer_schedule_migration.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(config, "f16a7b93c205")

    engine = create_sqlite_engine(db_path)
    service_id, room_id, session_id, volunteer_id, assignment_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    with Session(engine) as db:
        db.add_all(
            [
                ServiceModel(
                    id=service_id,
                    name="Culto existente",
                    starts_at=datetime(2026, 12, 20, 10),
                ),
                RoomModel(
                    id=room_id,
                    name="Sala existente",
                    is_active=True,
                    min_age_years=3,
                    max_age_years=5,
                ),
                VolunteerModel(
                    id=volunteer_id, full_name="Voluntário existente", is_active=True
                ),
            ]
        )
        db.flush()
        db.add(
            SessionModel(
                id=session_id,
                service_id=service_id,
                room_id=room_id,
                name="Sala existente",
                min_age_years=3,
                max_age_years=5,
                status="scheduled",
            )
        )
        db.flush()
        db.add(
            VolunteerAssignmentModel(
                id=assignment_id,
                service_id=service_id,
                session_id=session_id,
                volunteer_id=volunteer_id,
                role="Teacher",
            )
        )
        db.commit()
    engine.dispose()

    command.upgrade(config, "aa82bc10f6d4")
    engine = create_sqlite_engine(db_path)
    with Session(engine) as db:
        existing = db.get(VolunteerAssignmentModel, assignment_id)
        assert existing is not None and existing.role == "Teacher"
        assert existing.session_id == session_id
        assert db.scalars(select(VolunteerParticipationModel)).all() == []
        existing.session_id = None
        existing.role = "reception"
        db.commit()
    engine.dispose()

    with pytest.raises(
        RuntimeError, match="Downgrade would erase volunteer schedule data"
    ):
        command.downgrade(config, "f16a7b93c205")
