"""Offline, synthetic demonstration data. Never seeds a live installation."""

from __future__ import annotations

import random
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from church_city_kids.domain.scheduling import SessionStatus
from church_city_kids.infrastructure.persistence.database import create_sqlite_engine
from church_city_kids.infrastructure.persistence.database_backup import (
    backup_sqlite_database,
)
from church_city_kids.infrastructure.persistence.models import (
    AttendanceModel,
    ChildGuardianModel,
    ChildModel,
    FamilyModel,
    GuardianModel,
    MinistryProfileModel,
    MinistrySettingsModel,
    PagerAssignmentModel,
    PagerModel,
    RecurringServiceScheduleModel,
    RoomModel,
    ServiceModel,
    SessionClosureEventModel,
    SessionModel,
    UserModel,
    VolunteerAssignmentModel,
    VolunteerModel,
    VolunteerParticipationModel,
)
from church_city_kids.infrastructure.security.passwords import PasswordHasher
from church_city_kids.production import (
    DATABASE_NAME,
    admin_state,
    configure_database,
    prepare_database,
    require_current_schema,
    require_database_environment,
    require_key,
)
from church_city_kids.production_backup import replace_offline, validate_snapshot
from church_city_kids.production_upgrade import migrate_snapshot

DEMO_PORT = 8765
ADMIN_USERNAME = "demo.admin"
VOLUNTEER_USERNAME = "demo.recepcao"
# Public test-only password; never use it in production.
DEMO_INITIAL_PASSWORD = "ChurchCityDemo2026!"
INSTANCE_FILE = "instance.id"

SURNAMES = (
    "Almeida",
    "Barbosa",
    "Batista",
    "Cardoso",
    "Carvalho",
    "Castro",
    "Costa",
    "Dias",
    "Fernandes",
    "Ferreira",
    "Gomes",
    "Lima",
    "Lopes",
    "Martins",
    "Mendes",
    "Monteiro",
    "Moreira",
    "Nascimento",
    "Oliveira",
    "Pereira",
    "Ribeiro",
    "Rocha",
    "Santos",
    "Teixeira",
)
CHILD_NAMES = (
    "Alice",
    "Ana Clara",
    "Arthur",
    "Beatriz",
    "Bernardo",
    "Cecília",
    "Davi",
    "Elisa",
    "Gabriel",
    "Heloísa",
    "Helena",
    "Isabela",
    "João Miguel",
    "Júlia",
    "Laura",
    "Lívia",
    "Lucas",
    "Luísa",
    "Manuela",
    "Maria Clara",
    "Matheus",
    "Miguel",
    "Nicolas",
    "Pedro",
    "Rafael",
    "Samuel",
    "Sofia",
    "Theo",
    "Valentina",
    "Vitória",
)
ADULT_WOMEN = (
    "Adriana",
    "Aline",
    "Amanda",
    "Ana Paula",
    "Camila",
    "Carolina",
    "Daniela",
    "Fernanda",
    "Juliana",
    "Mariana",
    "Patrícia",
    "Renata",
    "Sandra",
    "Tatiana",
    "Vanessa",
)
ADULT_MEN = (
    "André",
    "Bruno",
    "Carlos",
    "Daniel",
    "Eduardo",
    "Felipe",
    "Fernando",
    "Gustavo",
    "Henrique",
    "Leandro",
    "Marcelo",
    "Paulo",
    "Ricardo",
    "Rodrigo",
    "Thiago",
)
ROOMS = (
    ("Berçário", 0, 2, 1),
    ("Pequeninos", 3, 5, 4),
    ("Exploradores", 6, 8, 7),
    ("Aventureiros", 9, 12, 10),
)


@dataclass(frozen=True)
class DemoCredentials:
    admin_password: str
    volunteer_password: str


def _empty_database(db: Session) -> MinistryProfileModel:
    profile = db.get(MinistryProfileModel, 1)
    if (
        profile is None
        or profile.setup_completed
        or profile.environment != "production"
    ):
        raise ValueError("Demonstration requires a newly initialized, empty database.")
    for model in (
        FamilyModel,
        ChildModel,
        GuardianModel,
        UserModel,
        RoomModel,
        ServiceModel,
        RecurringServiceScheduleModel,
        PagerModel,
        VolunteerModel,
    ):
        if db.scalar(select(func.count()).select_from(model)):
            raise ValueError("Refusing to seed an existing database.")
    return profile


def _seed(db: Session, today: date, credentials: DemoCredentials) -> None:
    """Populate only the unpublished database created by _build()."""
    profile = _empty_database(db)
    rng = random.Random(20261223)
    admin_id, volunteer_account_id = uuid4(), uuid4()
    hasher = PasswordHasher()
    db.add_all(
        [
            UserModel(
                id=admin_id,
                username=ADMIN_USERNAME,
                password_hash=hasher.hash(credentials.admin_password),
                role="admin",
                is_active=True,
            ),
            UserModel(
                id=volunteer_account_id,
                username=VOLUNTEER_USERNAME,
                password_hash=hasher.hash(credentials.volunteer_password),
                role="volunteer",
                is_active=True,
            ),
        ]
    )
    profile.environment = "demo"
    profile.church_name = "Igreja Exemplo"
    profile.ministry_name = "Ministério Kids — Demonstração"
    profile.setup_completed = True
    settings = db.get(MinistrySettingsModel, 1)
    if settings is None:
        raise ValueError("Ministry settings missing.")
    settings.pager_required = True
    rooms = [
        RoomModel(
            id=uuid4(), name=name, is_active=True, min_age_years=low, max_age_years=high
        )
        for name, low, high, _ in ROOMS
    ]
    db.add_all(rooms)
    pagers = [
        PagerModel(id=uuid4(), code=f"D-{i:03}", is_active=True) for i in range(1, 31)
    ]
    db.add_all(pagers)
    volunteers = [
        VolunteerModel(
            id=uuid4(),
            full_name=f"{rng.choice(ADULT_WOMEN if i % 2 else ADULT_MEN)} {surname}",
            is_active=True,
        )
        for i, surname in enumerate(rng.sample(SURNAMES, 12))
    ]
    db.add_all(volunteers)
    db.flush()

    children: list[tuple[ChildModel, UUID, int]] = []
    surnames = list(SURNAMES)
    rng.shuffle(surnames)
    for idx, surname in enumerate(surnames):
        family = FamilyModel(id=uuid4(), is_active=True)
        db.add(family)
        db.flush()
        guardians = [
            GuardianModel(
                id=uuid4(),
                family_id=family.id,
                full_name=f"{rng.choice(names)} {surname}",
                phone=None,
                is_active=True,
            )
            for names in (ADULT_WOMEN, ADULT_MEN)
        ]
        db.add_all(guardians)
        db.flush()
        count = 2 if idx % 2 == 0 else 1
        for number, name in enumerate(rng.sample(CHILD_NAMES, count)):
            group = (idx + number) % len(ROOMS)
            age = ROOMS[group][3]
            child = ChildModel(
                id=uuid4(),
                family_id=family.id,
                full_name=f"{name} {surname}",
                # Avoid age-band boundaries in the four historical services.
                birth_date=today - timedelta(days=age * 365 + 180),
                is_active=True,
            )
            db.add(child)
            db.flush()
            for relation, guardian in zip(("Mãe", "Pai"), guardians, strict=True):
                db.add(
                    ChildGuardianModel(
                        id=uuid4(),
                        child_id=child.id,
                        guardian_id=guardian.id,
                        relationship=relation,
                        authorized_pickup=True,
                    )
                )
            children.append((child, guardians[0].id, group))

    recurring = RecurringServiceScheduleModel(
        name="Culto de demonstração",
        frequency="daily",
        start_date=today,
        starts_at=time(9),
        ends_at=time(11),
        is_active=True,
    )
    db.add(recurring)
    db.flush()
    for offset in (-28, -21, -14, -7, 0, 1):
        service_day = today + timedelta(days=offset)
        start = datetime.combine(service_day, time(9))
        end = start + timedelta(hours=2)
        service = ServiceModel(
            id=uuid4(),
            name="Culto de demonstração",
            starts_at=start,
            ends_at=end,
            recurring_schedule_id=recurring.id if offset >= 0 else None,
            is_cancelled=False,
        )
        db.add(service)
        db.flush()
        historical = offset < 0
        sessions = [
            SessionModel(
                id=uuid4(),
                service_id=service.id,
                room_id=room.id,
                name=room.name,
                min_age_years=ROOMS[i][1],
                max_age_years=ROOMS[i][2],
                status=(
                    SessionStatus.CLOSED if historical else SessionStatus.SCHEDULED
                ).value,
            )
            for i, room in enumerate(rooms)
        ]
        db.add_all(sessions)
        db.flush()
        for i, volunteer in enumerate(rng.sample(volunteers, len(sessions) + 1)):
            session_id = sessions[i].id if i < len(sessions) else None
            role = "monitor" if session_id is not None else "reception"
            db.add(
                VolunteerAssignmentModel(
                    id=uuid4(),
                    service_id=service.id,
                    session_id=session_id,
                    volunteer_id=volunteer.id,
                    role=role,
                )
            )
            if historical:
                db.add(
                    VolunteerParticipationModel(
                        id=uuid4(),
                        service_id=service.id,
                        session_id=session_id,
                        volunteer_id=volunteer.id,
                        role=role,
                        confirmed_at=start,
                        confirmed_by_user_id=admin_id,
                    )
                )
        if not historical:
            continue
        family_times: dict[UUID, tuple[datetime, datetime]] = {}
        for child, guardian_id, group in rng.sample(children, rng.randint(24, 30)):
            checked_in = start + timedelta(minutes=rng.randint(0, 15))
            checked_out = end - timedelta(minutes=rng.randint(0, 10))
            db.add(
                AttendanceModel(
                    id=uuid4(),
                    child_id=child.id,
                    session_id=sessions[group].id,
                    checked_in_at=checked_in,
                    checked_out_at=checked_out,
                    checked_out_by_guardian_id=guardian_id,
                )
            )
            old_in, old_out = family_times.get(
                child.family_id, (checked_in, checked_out)
            )
            family_times[child.family_id] = (
                min(old_in, checked_in),
                max(old_out, checked_out),
            )
        for i, (family_id, (first, last)) in enumerate(family_times.items()):
            db.add(
                PagerAssignmentModel(
                    id=uuid4(),
                    pager_id=pagers[i].id,
                    family_id=family_id,
                    service_id=service.id,
                    assigned_at=first,
                    released_at=last,
                )
            )
        for session in sessions:
            db.add(
                SessionClosureEventModel(
                    id=uuid4(),
                    session_id=session.id,
                    action="closed",
                    occurred_at=end,
                    user_id=admin_id,
                    username=ADMIN_USERNAME,
                    reason=None,
                )
            )
    db.commit()


def _build(stage: Path, ini: Path, today: date) -> DemoCredentials:
    if stage.exists():
        raise ValueError("Demonstration staging path already exists.")
    prepare_database(stage, ini)
    credentials = DemoCredentials(
        admin_password=DEMO_INITIAL_PASSWORD,
        volunteer_password=DEMO_INITIAL_PASSWORD,
    )
    database = stage / DATABASE_NAME
    engine = create_sqlite_engine(database)
    try:
        with Session(engine) as db:
            _seed(db, today, credentials)
    finally:
        engine.dispose()
    require_database_environment(database, "demo")
    require_key(database)
    validate_snapshot(database)
    (stage / INSTANCE_FILE).write_text(uuid4().hex, encoding="ascii")
    return credentials


def require_demo_directory(data: Path) -> None:
    if (
        not data.is_absolute()
        or data.name != "Demo"
        or data.parent.name != "ChurchCityKids"
        or data != data.resolve()
    ):
        raise ValueError("Unexpected demonstration directory.")


def validate_demo(data: Path, ini: Path) -> Path:
    require_demo_directory(data)
    database = configure_database(data)
    require_current_schema(database, ini)
    require_database_environment(database, "demo")
    require_key(database)
    if not admin_state(database)[1]:
        raise ValueError("No active demonstration administrator.")
    return database


def prepare_demo(
    data: Path, ini: Path, *, today: date | None = None, reset: bool = False
) -> DemoCredentials | None:
    """Call with the per-user control and server locks held.

    Existing demo data is never silently reseeded. Reset archives the previous
    demo directory, restores the initial demo password and rotates the JWT key.
    Production is refused.
    """
    require_demo_directory(data)
    database = configure_database(data)
    if data.exists():
        require_database_environment(database, "demo")
        require_key(database)
        if not reset:
            try:
                require_current_schema(database, ini)
            except ValueError:
                # Migrate a disposable snapshot; retain an intact original.
                backup_dir = data / "backups" / "upgrade"
                backup_dir.mkdir(parents=True, exist_ok=True)
                original = backup_dir / f"before-{uuid4().hex}.db"
                backup_sqlite_database(database, original)
                require_database_environment(original, "demo")
                with tempfile.TemporaryDirectory(prefix=".upgrade-", dir=data) as tmp:
                    candidate = Path(tmp) / "candidate.db"
                    backup_sqlite_database(original, candidate)
                    migrate_snapshot(candidate, ini, environment="demo")
                    replace_offline(database, candidate)
            validate_demo(data, ini)
            return None
    elif reset:
        raise ValueError("No demonstration database to reset.")

    data.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix=".demo-", dir=data.parent) as tmp:
            stage = Path(tmp) / "new"
            credentials = _build(stage, ini, today or date.today())
            previous = None
            if reset:
                previous = data.with_name(f"{data.name}-before-reset-{uuid4().hex}")
                data.rename(previous)
            try:
                if data.exists():
                    raise ValueError("Demonstration directory appeared during setup.")
                stage.rename(data)
            except BaseException:
                if previous is not None and not data.exists():
                    previous.rename(data)
                raise
            return credentials
    finally:
        # The service must never inherit a disposable staging path.
        configure_database(data)
