from datetime import date, datetime, time, timedelta
from typing import cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from church_city_kids.application.add_child_guardian import AddChildGuardianRepository
from church_city_kids.application.assign_volunteer import (
    AssignVolunteerRepository,
)
from church_city_kids.application.attendance_regularization import (
    PendingAttendance,
    PendingAttendanceReport,
    PendingPagerReturn,
    is_previous_service,
)
from church_city_kids.application.check_in import CheckInRepository
from church_city_kids.application.check_out import CheckOutRepository
from church_city_kids.application.create_pager import (
    CreatePagerRepository,
)
from church_city_kids.application.create_room import CreateRoomRepository
from church_city_kids.application.create_service import CreateServiceRepository
from church_city_kids.application.get_child_attendance_history import (
    ChildAttendanceHistoryItem,
)
from church_city_kids.application.get_child_details import GetChildDetailsRepository
from church_city_kids.application.get_family_details import (
    GetFamilyDetailsRepository,
)
from church_city_kids.application.get_guardian_details import (
    GetGuardianDetailsRepository,
)
from church_city_kids.application.list_children import ListChildrenRepository
from church_city_kids.application.list_families import ListFamiliesRepository
from church_city_kids.application.list_guardians import (
    ListGuardiansRepository,
)
from church_city_kids.application.list_pager_inventory import (
    ListPagerInventoryRepository,
)
from church_city_kids.application.list_pagers import (
    ListPagersRepository,
)
from church_city_kids.application.list_rooms import ListRoomsRepository
from church_city_kids.application.list_service_attendances import (
    ServiceAttendanceItem,
)
from church_city_kids.application.list_volunteer_assignments import (
    ListVolunteerAssignmentsRepository,
    VolunteerAssignmentItem,
)
from church_city_kids.application.manage_session import (
    ManageSessionRepository,
)
from church_city_kids.application.registration import RegistrationRepository
from church_city_kids.application.remove_volunteer_assignment import (
    RemoveVolunteerAssignmentRepository,
)
from church_city_kids.application.update_pager_status import (
    UpdatePagerStatusRepository,
)
from church_city_kids.application.update_room import UpdateRoomRepository
from church_city_kids.domain.attendance import Attendance
from church_city_kids.domain.pager import Pager, PagerAssignment
from church_city_kids.domain.people import (
    Child,
    ChildGuardian,
    Family,
    Guardian,
    Volunteer,
)
from church_city_kids.domain.scheduling import (
    Room,
    Service,
    SessionStatus,
    VolunteerAssignment,
    normalize_room_name,
)
from church_city_kids.domain.scheduling import Session as DomainSession
from church_city_kids.domain.settings import MinistrySettings
from church_city_kids.domain.user import User, UserRole
from church_city_kids.infrastructure.persistence.models import (
    AttendanceModel,
    ChildGuardianModel,
    ChildModel,
    FamilyModel,
    GuardianModel,
    MinistrySettingsModel,
    PagerAssignmentModel,
    PagerModel,
    RoomModel,
    ServiceModel,
    SessionModel,
    UserModel,
    VolunteerAssignmentModel,
    VolunteerModel,
)


class ChildRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def add(self, child: Child) -> None:
        model = ChildModel(
            id=child.id,
            family_id=child.family_id,
            full_name=child.full_name,
            birth_date=child.birth_date,
            is_active=child.is_active,
        )
        self._session.add(model)

    def get(self, child_id: UUID) -> Child | None:
        model = self._session.get(ChildModel, child_id)

        if model is None:
            return None

        return Child(
            id=model.id,
            family_id=model.family_id,
            full_name=model.full_name,
            birth_date=model.birth_date,
            is_active=model.is_active,
        )


class SqlAlchemyUpdateChildRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_child(self, child_id: UUID) -> Child | None:
        return ChildRepository(self._session).get(child_id)

    def save_child(self, child: Child) -> None:
        model = self._session.get(ChildModel, child.id)

        if model is None:
            raise ValueError("Child not found during update")

        model.full_name = child.full_name
        model.birth_date = child.birth_date


class SqlAlchemyUpdateRoomRepository(UpdateRoomRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_room(self, room_id: UUID) -> Room | None:
        model = self._session.get(RoomModel, room_id)

        if model is None:
            return None

        return Room(
            id=model.id,
            name=model.name,
            is_active=model.is_active,
            min_age_years=model.min_age_years,
            max_age_years=model.max_age_years,
        )

    def room_name_exists(
        self,
        name: str,
        exclude_room_id: UUID,
    ) -> bool:
        normalized_name = normalize_room_name(name)

        statement = select(RoomModel.id).where(
            RoomModel.normalized_name == normalized_name,
            RoomModel.id != exclude_room_id,
        )

        return self._session.scalar(statement) is not None

    def save_room(self, room: Room) -> None:
        model = self._session.get(RoomModel, room.id)

        if model is None:
            raise ValueError("Room not found during update")

        model.name = room.name
        model.normalized_name = normalize_room_name(room.name)
        model.min_age_years = room.min_age_years
        model.max_age_years = room.max_age_years


class SqlAlchemyListChildrenRepository(ListChildrenRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def search_active_children(self, name: str) -> list[Child]:
        statement = (
            select(ChildModel)
            .where(
                ChildModel.is_active.is_(True),
                func.lower(ChildModel.full_name).contains(name.lower()),
            )
            .order_by(ChildModel.full_name)
        )

        models = self._session.scalars(statement).all()

        return [
            Child(
                id=model.id,
                family_id=model.family_id,
                full_name=model.full_name,
                birth_date=model.birth_date,
                is_active=model.is_active,
            )
            for model in models
        ]


class FamilyRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def add(self, family: Family) -> None:
        self._session.add(
            FamilyModel(
                id=family.id,
                is_active=family.is_active,
            )
        )

    def get(self, family_id: UUID) -> Family | None:
        model = self._session.get(FamilyModel, family_id)

        if model is None:
            return None

        return Family(
            id=model.id,
            is_active=model.is_active,
        )


class SqlAlchemyUpdateFamilyRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_family(self, family_id: UUID) -> Family | None:
        return FamilyRepository(self._session).get(family_id)

    def save_family(self, family: Family) -> None:
        model = self._session.get(FamilyModel, family.id)

        if model is None:
            raise ValueError("Family not found during update")

        model.is_active = family.is_active


class SqlAlchemyGetFamilyDetailsRepository(GetFamilyDetailsRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_family(self, family_id: UUID) -> Family | None:
        model = self._session.get(FamilyModel, family_id)

        if model is None:
            return None

        return Family(
            id=model.id,
            is_active=model.is_active,
        )

    def get_children_for_family(
        self,
        family_id: UUID,
    ) -> list[Child]:
        statement = (
            select(ChildModel)
            .where(ChildModel.family_id == family_id)
            .order_by(ChildModel.full_name, ChildModel.id)
        )

        models = self._session.scalars(statement).all()

        return [
            Child(
                id=model.id,
                family_id=model.family_id,
                full_name=model.full_name,
                birth_date=model.birth_date,
                is_active=model.is_active,
            )
            for model in models
        ]

    def get_guardians_for_family(
        self,
        family_id: UUID,
    ) -> list[Guardian]:
        statement = (
            select(GuardianModel)
            .where(GuardianModel.family_id == family_id)
            .order_by(GuardianModel.full_name, GuardianModel.id)
        )

        models = self._session.scalars(statement).all()

        return [
            Guardian(
                id=model.id,
                family_id=model.family_id,
                full_name=model.full_name,
                phone=model.phone,
                is_active=model.is_active,
            )
            for model in models
        ]


class SqlAlchemyListFamiliesRepository(ListFamiliesRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def search_active_families(self, name: str) -> list[Family]:
        normalized_name = name.strip().lower()

        matching_children = select(ChildModel.family_id).where(
            ChildModel.is_active.is_(True),
            func.lower(ChildModel.full_name).contains(normalized_name),
        )

        matching_guardians = select(GuardianModel.family_id).where(
            GuardianModel.is_active.is_(True),
            func.lower(GuardianModel.full_name).contains(normalized_name),
        )

        statement = (
            select(FamilyModel)
            .where(
                FamilyModel.is_active.is_(True),
                (
                    FamilyModel.id.in_(matching_children)
                    | FamilyModel.id.in_(matching_guardians)
                ),
            )
            .order_by(FamilyModel.id)
        )

        models = self._session.scalars(statement).all()

        return [
            Family(
                id=model.id,
                is_active=model.is_active,
            )
            for model in models
        ]


class GuardianRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def add(self, guardian: Guardian) -> None:
        self._session.add(
            GuardianModel(
                id=guardian.id,
                family_id=guardian.family_id,
                full_name=guardian.full_name,
                phone=guardian.phone,
                is_active=guardian.is_active,
            )
        )

    def get(self, guardian_id: UUID) -> Guardian | None:
        model = self._session.get(GuardianModel, guardian_id)

        if model is None:
            return None

        return Guardian(
            id=model.id,
            family_id=model.family_id,
            full_name=model.full_name,
            phone=model.phone,
            is_active=model.is_active,
        )


class SqlAlchemyUpdateGuardianRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_guardian(self, guardian_id: UUID) -> Guardian | None:
        return GuardianRepository(self._session).get(guardian_id)

    def save_guardian(self, guardian: Guardian) -> None:
        model = self._session.get(GuardianModel, guardian.id)

        if model is None:
            raise ValueError("Guardian not found during update")

        model.full_name = guardian.full_name
        model.phone = guardian.phone


class SqlAlchemyListGuardiansRepository(ListGuardiansRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def search_active_guardians(
        self,
        name: str,
    ) -> list[Guardian]:
        normalized_name = name.strip().lower()

        statement = (
            select(GuardianModel)
            .where(
                GuardianModel.is_active.is_(True),
                func.lower(GuardianModel.full_name).contains(normalized_name),
            )
            .order_by(
                GuardianModel.full_name,
                GuardianModel.id,
            )
        )

        models = self._session.scalars(statement).all()

        return [
            Guardian(
                id=model.id,
                family_id=model.family_id,
                full_name=model.full_name,
                phone=model.phone,
                is_active=model.is_active,
            )
            for model in models
        ]


class ChildGuardianRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def add(self, link: ChildGuardian) -> None:
        self._session.add(
            ChildGuardianModel(
                id=link.id,
                child_id=link.child_id,
                guardian_id=link.guardian_id,
                relationship=link.relationship,
                authorized_pickup=link.authorized_pickup,
            )
        )

    def get(self, link_id: UUID) -> ChildGuardian | None:
        model = self._session.get(ChildGuardianModel, link_id)

        if model is None:
            return None

        return ChildGuardian(
            id=model.id,
            child_id=model.child_id,
            guardian_id=model.guardian_id,
            relationship=model.relationship,
            authorized_pickup=model.authorized_pickup,
        )


class SqlAlchemyGetChildDetailsRepository(GetChildDetailsRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_child(self, child_id: UUID) -> Child | None:
        return ChildRepository(self._session).get(child_id)

    def get_guardians_for_child(
        self,
        child_id: UUID,
    ) -> list[tuple[Guardian, ChildGuardian]]:
        statement = (
            select(GuardianModel, ChildGuardianModel)
            .join(
                ChildGuardianModel,
                ChildGuardianModel.guardian_id == GuardianModel.id,
            )
            .where(ChildGuardianModel.child_id == child_id)
            .order_by(GuardianModel.full_name, GuardianModel.id)
        )

        rows = self._session.execute(statement).all()

        return [
            (
                Guardian(
                    id=guardian.id,
                    family_id=guardian.family_id,
                    full_name=guardian.full_name,
                    phone=guardian.phone,
                    is_active=guardian.is_active,
                ),
                ChildGuardian(
                    id=link.id,
                    child_id=link.child_id,
                    guardian_id=link.guardian_id,
                    relationship=link.relationship,
                    authorized_pickup=link.authorized_pickup,
                ),
            )
            for guardian, link in rows
        ]


class SqlAlchemyGetGuardianDetailsRepository(GetGuardianDetailsRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_guardian(self, guardian_id: UUID) -> Guardian | None:
        return GuardianRepository(self._session).get(guardian_id)

    def get_children_for_guardian(
        self,
        guardian_id: UUID,
    ) -> list[tuple[Child, ChildGuardian]]:
        statement = (
            select(ChildModel, ChildGuardianModel)
            .join(
                ChildGuardianModel,
                ChildGuardianModel.child_id == ChildModel.id,
            )
            .where(ChildGuardianModel.guardian_id == guardian_id)
            .order_by(ChildModel.full_name, ChildModel.id)
        )

        rows = self._session.execute(statement).all()

        return [
            (
                Child(
                    id=child.id,
                    family_id=child.family_id,
                    full_name=child.full_name,
                    birth_date=child.birth_date,
                    is_active=child.is_active,
                ),
                ChildGuardian(
                    id=link.id,
                    child_id=link.child_id,
                    guardian_id=link.guardian_id,
                    relationship=link.relationship,
                    authorized_pickup=link.authorized_pickup,
                ),
            )
            for child, link in rows
        ]


class SqlAlchemyAddChildGuardianRepository(AddChildGuardianRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_child(self, child_id: UUID) -> Child | None:
        return ChildRepository(self._session).get(child_id)

    def get_guardian(self, guardian_id: UUID) -> Guardian | None:
        return GuardianRepository(self._session).get(guardian_id)

    def get_child_guardians(self, child_id: UUID) -> list[ChildGuardian]:
        statement = select(ChildGuardianModel).where(
            ChildGuardianModel.child_id == child_id,
        )

        models = self._session.scalars(statement).all()

        return [
            ChildGuardian(
                id=model.id,
                child_id=model.child_id,
                guardian_id=model.guardian_id,
                relationship=model.relationship,
                authorized_pickup=model.authorized_pickup,
            )
            for model in models
        ]

    def add_child_guardian(self, link: ChildGuardian) -> None:
        ChildGuardianRepository(self._session).add(link)

    def add_guardian(self, guardian: Guardian) -> None:
        GuardianRepository(self._session).add(guardian)


class SqlAlchemyRegistrationRepository(RegistrationRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def add_family(self, family: Family) -> None:
        FamilyRepository(self._session).add(family)
        self._session.flush()

    def add_guardian(self, guardian: Guardian) -> None:
        GuardianRepository(self._session).add(guardian)

    def add_child(self, child: Child) -> None:
        ChildRepository(self._session).add(child)
        self._session.flush()

    def add_child_guardian(self, link: ChildGuardian) -> None:
        ChildGuardianRepository(self._session).add(link)


class SqlAlchemyCheckInRepository(CheckInRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_sessions_for_service(self, service_id: UUID) -> list[DomainSession]:
        return SqlAlchemyCreateSessionRepository(
            self._session
        ).get_sessions_for_service(service_id)

    def get_room(self, room_id: UUID) -> Room | None:
        return SqlAlchemyCreateSessionRepository(self._session).get_room(room_id)

    def save_session(self, session: DomainSession) -> None:
        SqlAlchemyManageSessionRepository(self._session).save_session(session)

    def get_child(self, child_id: UUID) -> Child | None:
        return ChildRepository(self._session).get(child_id)

    def get_family(self, family_id: UUID) -> Family | None:
        return FamilyRepository(self._session).get(family_id)

    def get_session(self, session_id: UUID) -> DomainSession | None:
        model = self._session.get(SessionModel, session_id)

        if model is None:
            return None

        return DomainSession(
            id=model.id,
            service_id=model.service_id,
            room_id=model.room_id,
            name=model.name,
            min_age_years=model.min_age_years,
            max_age_years=model.max_age_years,
            status=SessionStatus(model.status.lower()),
        )

    def get_service(self, service_id: UUID) -> Service | None:
        model = self._session.get(ServiceModel, service_id)

        if model is None:
            return None

        return Service(
            id=model.id,
            name=model.name,
            starts_at=model.starts_at,
            ends_at=model.ends_at,
        )

    def get_active_attendances(
        self,
        child_id: UUID,
    ) -> list[Attendance]:
        statement = select(AttendanceModel).where(
            AttendanceModel.child_id == child_id,
            AttendanceModel.checked_out_at.is_(None),
            AttendanceModel.regularized_at.is_(None),
        )

        models = self._session.scalars(statement).all()

        return [
            Attendance(
                id=model.id,
                child_id=model.child_id,
                session_id=model.session_id,
                checked_in_at=model.checked_in_at,
                checked_out_at=model.checked_out_at,
            )
            for model in models
        ]

    def add_attendance(self, attendance: Attendance) -> None:
        self._session.add(
            AttendanceModel(
                id=attendance.id,
                child_id=attendance.child_id,
                session_id=attendance.session_id,
                checked_in_at=attendance.checked_in_at,
                checked_out_at=attendance.checked_out_at,
            )
        )

    def get_pager(self, pager_id: UUID) -> Pager | None:
        model = self._session.get(PagerModel, pager_id)

        if model is None:
            return None

        return Pager(
            id=model.id,
            code=model.code,
            is_active=model.is_active,
        )

    def get_active_pager_assignments(
        self,
        *,
        family_id: UUID,
        service_id: UUID,
        pager_id: UUID | None = None,
    ) -> list[PagerAssignment]:
        assignment_scope = (PagerAssignmentModel.family_id == family_id) & (
            PagerAssignmentModel.service_id == service_id
        )

        if pager_id is not None:
            assignment_scope = assignment_scope | (
                PagerAssignmentModel.pager_id == pager_id
            )

        statement = select(PagerAssignmentModel).where(
            PagerAssignmentModel.released_at.is_(None),
            assignment_scope,
        )

        models = self._session.scalars(statement).all()

        return [
            PagerAssignment(
                id=model.id,
                pager_id=model.pager_id,
                family_id=model.family_id,
                service_id=model.service_id,
                assigned_at=model.assigned_at,
                released_at=model.released_at,
            )
            for model in models
        ]

    def add_pager_assignment(
        self,
        assignment: PagerAssignment,
    ) -> None:
        self._session.add(
            PagerAssignmentModel(
                id=assignment.id,
                pager_id=assignment.pager_id,
                family_id=assignment.family_id,
                service_id=assignment.service_id,
                assigned_at=assignment.assigned_at,
                released_at=assignment.released_at,
            )
        )

    def pager_is_required(self) -> bool:
        settings = SqlAlchemyMinistrySettingsRepository(self._session).get()

        return settings.pager_required if settings is not None else False


class SqlAlchemyCheckOutRepository(CheckOutRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_child(self, child_id: UUID) -> Child | None:
        return ChildRepository(self._session).get(child_id)

    def get_guardian(self, guardian_id: UUID) -> Guardian | None:
        return GuardianRepository(self._session).get(guardian_id)

    def get_child_guardian(
        self,
        child_id: UUID,
        guardian_id: UUID,
    ) -> ChildGuardian | None:
        statement = select(ChildGuardianModel).where(
            ChildGuardianModel.child_id == child_id,
            ChildGuardianModel.guardian_id == guardian_id,
        )
        model = self._session.scalar(statement)

        if model is None:
            return None

        return ChildGuardian(
            id=model.id,
            child_id=model.child_id,
            guardian_id=model.guardian_id,
            relationship=model.relationship,
            authorized_pickup=model.authorized_pickup,
        )

    def get_attendance(
        self,
        attendance_id: UUID,
    ) -> Attendance | None:
        model = self._session.get(AttendanceModel, attendance_id)

        if model is None:
            return None

        return Attendance(
            id=model.id,
            child_id=model.child_id,
            session_id=model.session_id,
            checked_in_at=model.checked_in_at,
            checked_out_at=model.checked_out_at,
            checked_out_by_guardian_id=model.checked_out_by_guardian_id,
            regularized_at=model.regularized_at,
            regularized_by_user_id=model.regularized_by_user_id,
        )

    def save_attendance(
        self,
        attendance: Attendance,
    ) -> None:
        model = self._session.get(AttendanceModel, attendance.id)

        if model is None:
            return

        model.checked_out_at = attendance.checked_out_at
        model.checked_out_by_guardian_id = attendance.checked_out_by_guardian_id

    def get_active_family_pager_assignment(
        self,
        family_id: UUID,
        session_id: UUID,
    ) -> PagerAssignment | None:
        statement = (
            select(PagerAssignmentModel)
            .join(
                SessionModel,
                SessionModel.service_id == PagerAssignmentModel.service_id,
            )
            .where(
                SessionModel.id == session_id,
                PagerAssignmentModel.family_id == family_id,
                PagerAssignmentModel.released_at.is_(None),
            )
        )

        model = self._session.scalar(statement)

        if model is None:
            return None

        return PagerAssignment(
            id=model.id,
            pager_id=model.pager_id,
            family_id=model.family_id,
            service_id=model.service_id,
            assigned_at=model.assigned_at,
            released_at=model.released_at,
        )

    def has_other_active_family_attendances(
        self,
        *,
        family_id: UUID,
        service_id: UUID,
        exclude_attendance_id: UUID,
    ) -> bool:
        statement = (
            select(AttendanceModel.id)
            .join(
                ChildModel,
                AttendanceModel.child_id == ChildModel.id,
            )
            .join(
                SessionModel,
                AttendanceModel.session_id == SessionModel.id,
            )
            .where(
                ChildModel.family_id == family_id,
                SessionModel.service_id == service_id,
                AttendanceModel.checked_out_at.is_(None),
                AttendanceModel.regularized_at.is_(None),
                AttendanceModel.id != exclude_attendance_id,
            )
            .limit(1)
        )

        return self._session.scalar(statement) is not None

    def save_pager_assignment(
        self,
        assignment: PagerAssignment,
    ) -> None:
        model = self._session.get(
            PagerAssignmentModel,
            assignment.id,
        )

        if model is None:
            raise ValueError("Pager assignment not found")

        model.released_at = assignment.released_at


class SqlAlchemyCreateServiceRepository(CreateServiceRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_active_rooms(self) -> list[Room]:
        statement = (
            select(RoomModel)
            .where(RoomModel.is_active.is_(True))
            .order_by(RoomModel.name)
        )

        models = self._session.scalars(statement).all()

        return [
            Room(
                id=model.id,
                name=model.name,
                is_active=model.is_active,
                min_age_years=model.min_age_years,
                max_age_years=model.max_age_years,
            )
            for model in models
        ]

    def add_service(
        self,
        service: Service,
        recurring_schedule_id: int | None = None,
    ) -> None:
        self._session.add(
            ServiceModel(
                id=service.id,
                name=service.name,
                starts_at=service.starts_at,
                ends_at=service.ends_at,
                recurring_schedule_id=recurring_schedule_id,
            )
        )

    def add_session(self, session: DomainSession) -> None:
        self._session.add(
            SessionModel(
                id=session.id,
                service_id=session.service_id,
                room_id=session.room_id,
                name=session.name,
                min_age_years=session.min_age_years,
                max_age_years=session.max_age_years,
                status=session.status.value,
            )
        )

    def occurrence_exists(
        self,
        schedule_id: int,
        target_date: date,
    ) -> bool:
        statement = select(ServiceModel.id).where(
            ServiceModel.recurring_schedule_id == schedule_id,
            ServiceModel.starts_at >= datetime.combine(target_date, time.min),
            ServiceModel.starts_at
            < datetime.combine(
                target_date + timedelta(days=1),
                time.min,
            ),
        )
        return self._session.scalar(statement) is not None


class SqlAlchemyCreateRoomRepository(CreateRoomRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def room_name_exists(self, name: str) -> bool:
        normalized_name = normalize_room_name(name)

        statement = select(RoomModel.name)
        existing_names = self._session.scalars(statement)

        return any(
            normalize_room_name(existing_name) == normalized_name
            for existing_name in existing_names
        )

    def add_room(self, room: Room) -> None:
        self._session.add(
            RoomModel(
                id=room.id,
                name=room.name,
                normalized_name=normalize_room_name(room.name),
                is_active=room.is_active,
                min_age_years=room.min_age_years,
                max_age_years=room.max_age_years,
            )
        )


class SqlAlchemyListRoomsRepository(ListRoomsRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_active_rooms(self) -> list[Room]:
        statement = (
            select(RoomModel)
            .where(RoomModel.is_active.is_(True))
            .order_by(RoomModel.name)
        )

        models = self._session.scalars(statement).all()

        return [
            Room(
                id=model.id,
                name=model.name,
                is_active=model.is_active,
                min_age_years=model.min_age_years,
                max_age_years=model.max_age_years,
            )
            for model in models
        ]


class SqlAlchemyManageSessionRepository(ManageSessionRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_session(self, session_id: UUID) -> DomainSession | None:
        model = self._session.get(SessionModel, session_id)

        if model is None:
            return None

        return DomainSession(
            id=model.id,
            service_id=model.service_id,
            room_id=model.room_id,
            name=model.name,
            min_age_years=model.min_age_years,
            max_age_years=model.max_age_years,
            status=SessionStatus(model.status.lower()),
        )

    def count_active_attendances(self, session_id: UUID) -> int:
        statement = (
            select(func.count())
            .select_from(AttendanceModel)
            .where(
                AttendanceModel.session_id == session_id,
                AttendanceModel.checked_out_at.is_(None),
                AttendanceModel.regularized_at.is_(None),
            )
        )

        return self._session.scalar(statement) or 0

    def save_session(self, session: DomainSession) -> None:
        model = self._session.get(SessionModel, session.id)

        if model is None:
            raise ValueError("Session not found")

        model.status = session.status.value


class SqlAlchemyCreateSessionRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_service(self, service_id: UUID) -> Service | None:
        model = self._session.get(ServiceModel, service_id)

        if model is None:
            return None

        return Service(
            id=model.id,
            name=model.name,
            starts_at=model.starts_at,
            ends_at=model.ends_at,
        )

    def get_room(self, room_id: UUID) -> Room | None:
        model = self._session.get(RoomModel, room_id)

        if model is None:
            return None

        return Room(
            id=model.id,
            name=model.name,
            is_active=model.is_active,
            min_age_years=model.min_age_years,
            max_age_years=model.max_age_years,
        )

    def get_sessions_for_service(
        self,
        service_id: UUID,
    ) -> list[DomainSession]:
        statement = (
            select(SessionModel)
            .where(SessionModel.service_id == service_id)
            .order_by(SessionModel.name)
        )

        models = self._session.scalars(statement).all()

        return [
            DomainSession(
                id=model.id,
                service_id=model.service_id,
                room_id=model.room_id,
                name=model.name,
                min_age_years=model.min_age_years,
                max_age_years=model.max_age_years,
                status=SessionStatus(model.status.lower()),
            )
            for model in models
        ]

    def add_session(self, session: DomainSession) -> None:
        self._session.add(
            SessionModel(
                id=session.id,
                service_id=session.service_id,
                room_id=session.room_id,
                name=session.name,
                min_age_years=session.min_age_years,
                max_age_years=session.max_age_years,
                status=session.status.value,
            )
        )


class SqlAlchemyMinistrySettingsRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get(self) -> MinistrySettings | None:
        model = self._session.get(MinistrySettingsModel, 1)

        if model is None:
            return None

        return MinistrySettings(
            pager_required=model.pager_required,
        )

    def save(self, settings: MinistrySettings) -> None:
        model = self._session.get(MinistrySettingsModel, 1)

        if model is None:
            raise ValueError("Ministry settings not found")

        model.pager_required = settings.pager_required


class SqlAlchemyUserRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_by_username(self, username: str) -> User | None:
        statement = select(UserModel).where(
            func.lower(UserModel.username) == username.lower()
        )

        model = self._session.scalar(statement)

        if model is None:
            return None

        return self._to_domain(model)

    def get_by_id(self, user_id: UUID) -> User | None:
        model = self._session.get(UserModel, user_id)

        if model is None:
            return None

        return self._to_domain(model)

    def add(self, user: User) -> None:
        self._session.add(
            UserModel(
                id=user.id,
                username=user.username,
                password_hash=user.password_hash,
                is_active=user.is_active,
                role=user.role,
            )
        )

    def update(self, user: User) -> None:
        model = self._session.get(UserModel, user.id)

        if model is None:
            raise ValueError("User not found")

        model.is_active = user.is_active

    def update_profile(self, user: User) -> None:
        model = self._session.get(UserModel, user.id)

        if model is None:
            raise ValueError("User not found")

        model.username = user.username
        model.role = user.role

    def update_password_hash(
        self,
        user_id: UUID,
        password_hash: str,
    ) -> None:
        model = self._session.get(UserModel, user_id)

        if model is None:
            return

        model.password_hash = password_hash
        self._session.flush()

    @staticmethod
    def _to_domain(model: UserModel) -> User:
        role = model.role

        if role not in ("admin", "volunteer"):
            raise ValueError(f"Invalid user role: {role}")

        return User(
            id=model.id,
            username=model.username,
            password_hash=model.password_hash,
            is_active=model.is_active,
            role=cast(UserRole, role),
        )

    def list_all(self) -> list[User]:
        statement = select(UserModel).order_by(UserModel.username.asc())

        models = self._session.scalars(statement).all()

        return [self._to_domain(model) for model in models]


class SqlAlchemyVolunteerRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def add(self, volunteer: Volunteer) -> None:
        self._session.add(
            VolunteerModel(
                id=volunteer.id,
                full_name=volunteer.full_name,
                is_active=volunteer.is_active,
            )
        )

    def get_by_id(self, volunteer_id: UUID) -> Volunteer | None:
        model = self._session.get(VolunteerModel, volunteer_id)

        if model is None:
            return None

        return self._to_domain(model)

    def list_all(self) -> list[Volunteer]:
        statement = select(VolunteerModel).order_by(
            VolunteerModel.full_name.asc(),
            VolunteerModel.id.asc(),
        )

        models = self._session.scalars(statement).all()

        return [self._to_domain(model) for model in models]

    def update(self, volunteer: Volunteer) -> None:
        model = self._session.get(VolunteerModel, volunteer.id)

        if model is None:
            raise ValueError("Volunteer not found")

        model.full_name = volunteer.full_name
        model.is_active = volunteer.is_active

    @staticmethod
    def _to_domain(model: VolunteerModel) -> Volunteer:
        return Volunteer(
            id=model.id,
            full_name=model.full_name,
            is_active=model.is_active,
        )


class SqlAlchemyUpdateChildGuardianRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_child_guardian(
        self,
        child_id: UUID,
        guardian_id: UUID,
    ) -> ChildGuardian | None:
        model = self._session.scalar(
            select(ChildGuardianModel).where(
                ChildGuardianModel.child_id == child_id,
                ChildGuardianModel.guardian_id == guardian_id,
            )
        )

        if model is None:
            return None

        return ChildGuardian(
            id=model.id,
            child_id=model.child_id,
            guardian_id=model.guardian_id,
            relationship=model.relationship,
            authorized_pickup=model.authorized_pickup,
        )

    def save_child_guardian(self, link: ChildGuardian) -> None:
        model = self._session.get(ChildGuardianModel, link.id)

        if model is None:
            raise ValueError("Child guardian link not found")

        model.relationship = link.relationship
        model.authorized_pickup = link.authorized_pickup


class SqlAlchemyRemoveChildGuardianRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_child_guardian(
        self,
        child_id: UUID,
        guardian_id: UUID,
    ) -> ChildGuardian | None:
        model = self._session.scalar(
            select(ChildGuardianModel).where(
                ChildGuardianModel.child_id == child_id,
                ChildGuardianModel.guardian_id == guardian_id,
            )
        )

        if model is None:
            return None

        return ChildGuardian(
            id=model.id,
            child_id=model.child_id,
            guardian_id=model.guardian_id,
            relationship=model.relationship,
            authorized_pickup=model.authorized_pickup,
        )

    def delete_child_guardian(
        self,
        link: ChildGuardian,
    ) -> None:
        model = self._session.get(ChildGuardianModel, link.id)

        if model is None:
            raise ValueError("Child guardian link not found")

        self._session.delete(model)


class SqlAlchemyChildAttendanceHistoryRepository:
    def __init__(self, session: DbSession) -> None:
        self.session = session

    def list_by_child(
        self,
        child_id: UUID,
    ) -> list[ChildAttendanceHistoryItem]:
        statement = (
            select(
                AttendanceModel,
                ServiceModel.name,
                ServiceModel.starts_at,
                RoomModel.name,
                GuardianModel.full_name,
            )
            .join(
                SessionModel,
                AttendanceModel.session_id == SessionModel.id,
            )
            .join(
                ServiceModel,
                SessionModel.service_id == ServiceModel.id,
            )
            .join(
                RoomModel,
                SessionModel.room_id == RoomModel.id,
            )
            .outerjoin(
                GuardianModel,
                AttendanceModel.checked_out_by_guardian_id == GuardianModel.id,
            )
            .where(AttendanceModel.child_id == child_id)
            .order_by(
                AttendanceModel.checked_in_at.desc(),
                AttendanceModel.id.desc(),
            )
        )

        rows = self.session.execute(statement).all()

        return [
            ChildAttendanceHistoryItem(
                attendance_id=attendance.id,
                child_id=attendance.child_id,
                service_name=service_name,
                service_starts_at=service_starts_at,
                room_name=room_name,
                checked_in_at=attendance.checked_in_at,
                checked_out_at=attendance.checked_out_at,
                checked_out_by_guardian_name=guardian_name,
                regularized_at=attendance.regularized_at,
                regularized_by_user_id=attendance.regularized_by_user_id,
            )
            for (
                attendance,
                service_name,
                service_starts_at,
                room_name,
                guardian_name,
            ) in rows
        ]


class SqlAlchemyServiceAttendanceRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def list_active_by_service(
        self,
        service_id: UUID,
    ) -> list[ServiceAttendanceItem]:
        statement = (
            select(
                AttendanceModel,
                ChildModel.full_name,
                RoomModel.id,
                RoomModel.name,
                PagerModel.code,
            )
            .join(
                SessionModel,
                AttendanceModel.session_id == SessionModel.id,
            )
            .join(
                ChildModel,
                AttendanceModel.child_id == ChildModel.id,
            )
            .outerjoin(
                PagerAssignmentModel,
                (PagerAssignmentModel.family_id == ChildModel.family_id)
                & (PagerAssignmentModel.service_id == service_id)
                & (PagerAssignmentModel.released_at.is_(None)),
            )
            .outerjoin(
                PagerModel,
                PagerAssignmentModel.pager_id == PagerModel.id,
            )
            .join(
                RoomModel,
                SessionModel.room_id == RoomModel.id,
            )
            .where(
                SessionModel.service_id == service_id,
                AttendanceModel.checked_out_at.is_(None),
                AttendanceModel.regularized_at.is_(None),
            )
            .order_by(
                RoomModel.name,
                ChildModel.full_name,
                AttendanceModel.checked_in_at,
                AttendanceModel.id,
            )
        )

        rows = self._session.execute(statement).all()

        return [
            ServiceAttendanceItem(
                attendance_id=attendance.id,
                service_id=service_id,
                child_id=attendance.child_id,
                child_name=child_name,
                room_id=room_id,
                room_name=room_name,
                checked_in_at=attendance.checked_in_at,
                checked_out_at=attendance.checked_out_at,
                pager_code=pager_code,
            )
            for (
                attendance,
                child_name,
                room_id,
                room_name,
                pager_code,
            ) in rows
        ]


class SqlAlchemyAssignVolunteerRepository(AssignVolunteerRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_session(self, session_id: UUID) -> DomainSession | None:
        model = self._session.get(SessionModel, session_id)

        if model is None:
            return None

        return DomainSession(
            id=model.id,
            service_id=model.service_id,
            room_id=model.room_id,
            name=model.name,
            min_age_years=model.min_age_years,
            max_age_years=model.max_age_years,
            status=SessionStatus(model.status.lower()),
        )

    def get_volunteer(self, volunteer_id: UUID) -> Volunteer | None:
        return SqlAlchemyVolunteerRepository(self._session).get_by_id(volunteer_id)

    def get_assignments_for_service(
        self,
        service_id: UUID,
    ) -> list[VolunteerAssignment]:
        statement = (
            select(VolunteerAssignmentModel)
            .where(VolunteerAssignmentModel.service_id == service_id)
            .order_by(VolunteerAssignmentModel.id)
        )

        models = self._session.scalars(statement).all()

        return [
            VolunteerAssignment(
                id=model.id,
                service_id=model.service_id,
                session_id=model.session_id,
                volunteer_id=model.volunteer_id,
                role=model.role,
            )
            for model in models
        ]

    def add_assignment(
        self,
        assignment: VolunteerAssignment,
    ) -> None:
        self._session.add(
            VolunteerAssignmentModel(
                id=assignment.id,
                service_id=assignment.service_id,
                session_id=assignment.session_id,
                volunteer_id=assignment.volunteer_id,
                role=assignment.role,
            )
        )


class SqlAlchemyListVolunteerAssignmentsRepository(ListVolunteerAssignmentsRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def service_exists(self, service_id: UUID) -> bool:
        return self._session.get(ServiceModel, service_id) is not None

    def list_for_service(
        self,
        service_id: UUID,
    ) -> list[VolunteerAssignmentItem]:
        statement = (
            select(VolunteerAssignmentModel, VolunteerModel.full_name)
            .join(
                VolunteerModel,
                VolunteerAssignmentModel.volunteer_id == VolunteerModel.id,
            )
            .where(VolunteerAssignmentModel.service_id == service_id)
            .order_by(
                VolunteerAssignmentModel.session_id,
                VolunteerModel.full_name,
                VolunteerAssignmentModel.id,
            )
        )

        rows = self._session.execute(statement).all()

        return [
            VolunteerAssignmentItem(
                assignment_id=assignment.id,
                service_id=assignment.service_id,
                session_id=assignment.session_id,
                volunteer_id=assignment.volunteer_id,
                volunteer_name=volunteer_name,
                role=assignment.role,
            )
            for assignment, volunteer_name in rows
        ]


class SqlAlchemyRemoveVolunteerAssignmentRepository(
    RemoveVolunteerAssignmentRepository
):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_by_id(
        self,
        assignment_id: UUID,
    ) -> VolunteerAssignment | None:
        model = self._session.get(
            VolunteerAssignmentModel,
            assignment_id,
        )

        if model is None:
            return None

        return VolunteerAssignment(
            id=model.id,
            service_id=model.service_id,
            session_id=model.session_id,
            volunteer_id=model.volunteer_id,
            role=model.role,
        )

    def delete(self, assignment: VolunteerAssignment) -> None:
        model = self._session.get(
            VolunteerAssignmentModel,
            assignment.id,
        )

        if model is not None:
            self._session.delete(model)


class SqlAlchemyListPagersRepository(ListPagersRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def service_exists(self, service_id: UUID) -> bool:
        return self._session.get(ServiceModel, service_id) is not None

    def list_for_service(
        self,
        service_id: UUID,
    ) -> list[tuple[Pager, UUID | None, bool]]:
        statement = (
            select(
                PagerModel,
                PagerAssignmentModel.family_id,
                PagerAssignmentModel.service_id,
            )
            .outerjoin(
                PagerAssignmentModel,
                (PagerAssignmentModel.pager_id == PagerModel.id)
                & (PagerAssignmentModel.released_at.is_(None)),
            )
            .order_by(PagerModel.code.asc())
        )

        results = self._session.execute(statement).all()

        return [
            (
                Pager(
                    id=pager_model.id,
                    code=pager_model.code,
                    is_active=pager_model.is_active,
                ),
                family_id if assigned_service_id == service_id else None,
                assigned_service_id is not None,
            )
            for pager_model, family_id, assigned_service_id in results
        ]


class SqlAlchemyCreatePagerRepository(CreatePagerRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def pager_code_exists(self, code: str) -> bool:
        statement = select(PagerModel.id).where(PagerModel.code == code)

        return self._session.scalar(statement) is not None

    def add_pager(self, pager: Pager) -> None:
        self._session.add(
            PagerModel(
                id=pager.id,
                code=pager.code,
                is_active=pager.is_active,
            )
        )


class SqlAlchemyUpdatePagerStatusRepository(UpdatePagerStatusRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def get_pager(self, pager_id: UUID) -> Pager | None:
        model = self._session.get(PagerModel, pager_id)

        if model is None:
            return None

        return Pager(
            id=model.id,
            code=model.code,
            is_active=model.is_active,
        )

    def has_active_assignment(self, pager_id: UUID) -> bool:
        statement = (
            select(PagerAssignmentModel.id)
            .where(
                PagerAssignmentModel.pager_id == pager_id,
                PagerAssignmentModel.released_at.is_(None),
            )
            .limit(1)
        )

        return self._session.scalar(statement) is not None

    def save_pager(self, pager: Pager) -> None:
        model = self._session.get(PagerModel, pager.id)

        if model is None:
            raise ValueError("Pager not found")

        model.is_active = pager.is_active


class SqlAlchemyListPagerInventoryRepository(ListPagerInventoryRepository):
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def list_inventory(self) -> list[tuple[Pager, bool]]:
        statement = (
            select(
                PagerModel,
                PagerAssignmentModel.id,
            )
            .outerjoin(
                PagerAssignmentModel,
                (PagerAssignmentModel.pager_id == PagerModel.id)
                & (PagerAssignmentModel.released_at.is_(None)),
            )
            .order_by(PagerModel.code.asc())
        )

        results = self._session.execute(statement).all()

        return [
            (
                Pager(
                    id=pager_model.id,
                    code=pager_model.code,
                    is_active=pager_model.is_active,
                ),
                assignment_id is not None,
            )
            for pager_model, assignment_id in results
        ]


class SqlAlchemyAttendanceRegularizationRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def list_pending(
        self, service_id: UUID, now: datetime
    ) -> PendingAttendanceReport | None:
        current = self._session.get(ServiceModel, service_id)
        if current is None:
            return None

        previous_services = self._session.scalars(
            select(ServiceModel).where(ServiceModel.starts_at < current.starts_at)
        ).all()
        previous = {
            service.id: service
            for service in previous_services
            if is_previous_service(
                starts_at=service.starts_at,
                ends_at=service.ends_at,
                current_starts_at=current.starts_at,
                now=now,
            )
        }

        if not previous:
            return PendingAttendanceReport(attendances=[], pager_assignments=[])

        rows = self._session.execute(
            select(AttendanceModel, ChildModel, SessionModel, RoomModel.name)
            .select_from(AttendanceModel)
            .join(ChildModel, AttendanceModel.child_id == ChildModel.id)
            .join(SessionModel, AttendanceModel.session_id == SessionModel.id)
            .join(RoomModel, RoomModel.id == SessionModel.room_id)
            .where(
                SessionModel.service_id.in_(previous),
                AttendanceModel.checked_out_at.is_(None),
                AttendanceModel.regularized_at.is_(None),
            )
            .order_by(SessionModel.service_id, ChildModel.full_name, AttendanceModel.id)
        ).all()
        attendances = [
            PendingAttendance(
                attendance_id=attendance.id,
                child_id=child.id,
                child_name=child.full_name,
                family_id=child.family_id,
                service_id=session.service_id,
                service_name=previous[session.service_id].name,
                service_starts_at=previous[session.service_id].starts_at,
                session_id=session.id,
                room_name=room_name,
                checked_in_at=attendance.checked_in_at,
            )
            for attendance, child, session, room_name in rows
        ]

        occupied_families = {(item.service_id, item.family_id) for item in attendances}
        pager_rows = self._session.execute(
            select(PagerAssignmentModel, PagerModel.code)
            .select_from(PagerAssignmentModel)
            .join(PagerModel, PagerAssignmentModel.pager_id == PagerModel.id)
            .where(
                PagerAssignmentModel.service_id.in_(previous),
                PagerAssignmentModel.released_at.is_(None),
            )
            .order_by(PagerModel.code)
        ).all()
        pager_assignments = [
            PendingPagerReturn(
                assignment_id=assignment.id,
                pager_id=assignment.pager_id,
                pager_code=code,
                family_id=assignment.family_id,
                service_id=assignment.service_id,
                service_name=previous[assignment.service_id].name,
                assigned_at=assignment.assigned_at,
                can_confirm_return=(assignment.service_id, assignment.family_id)
                not in occupied_families,
            )
            for assignment, code in pager_rows
        ]
        return PendingAttendanceReport(
            attendances=attendances, pager_assignments=pager_assignments
        )

    def regularize_attendances(
        self, attendance_ids: list[UUID], user_id: UUID, occurred_at: datetime
    ) -> None:
        for attendance_id in attendance_ids:
            attendance = self._session.get(AttendanceModel, attendance_id)
            assert attendance is not None
            attendance.regularized_at = occurred_at
            attendance.regularized_by_user_id = user_id

    def confirm_pager_return(self, assignment_id: UUID, occurred_at: datetime) -> None:
        assignment = self._session.get(PagerAssignmentModel, assignment_id)
        assert assignment is not None
        assignment.released_at = occurred_at


class SqlAlchemyFamilyManagementRepository(SqlAlchemyRegistrationRepository):
    def get_family(self, family_id: UUID) -> Family | None:
        return FamilyRepository(self._session).get(family_id)

    def get_children_for_family(self, family_id: UUID) -> list[Child]:
        return SqlAlchemyGetFamilyDetailsRepository(
            self._session
        ).get_children_for_family(family_id)

    def get_guardians_for_family(self, family_id: UUID) -> list[Guardian]:
        return SqlAlchemyGetFamilyDetailsRepository(
            self._session
        ).get_guardians_for_family(family_id)

    def get_child(self, child_id: UUID) -> Child | None:
        return ChildRepository(self._session).get(child_id)

    def get_guardian(self, guardian_id: UUID) -> Guardian | None:
        return GuardianRepository(self._session).get(guardian_id)

    def get_child_guardians(self, child_id: UUID) -> list[ChildGuardian]:
        return SqlAlchemyAddChildGuardianRepository(self._session).get_child_guardians(
            child_id
        )

    def get_links_for_family(self, family_id: UUID) -> list[ChildGuardian]:
        statement = (
            select(ChildGuardianModel)
            .join(ChildModel, ChildModel.id == ChildGuardianModel.child_id)
            .where(ChildModel.family_id == family_id)
        )
        return [
            ChildGuardian(
                id=model.id,
                child_id=model.child_id,
                guardian_id=model.guardian_id,
                relationship=model.relationship,
                authorized_pickup=model.authorized_pickup,
            )
            for model in self._session.scalars(statement)
        ]

    def get_link(self, link_id: UUID) -> ChildGuardian | None:
        self._session.flush()
        return ChildGuardianRepository(self._session).get(link_id)

    def save_child_guardian(self, link: ChildGuardian) -> None:
        SqlAlchemyUpdateChildGuardianRepository(self._session).save_child_guardian(link)

    def search_family_ids(self, query: str) -> list[UUID]:
        statement = select(FamilyModel.id)
        if query:
            token = query.lower()
            matching_children = select(ChildModel.family_id).where(
                func.lower(ChildModel.full_name).contains(token, autoescape=True)
            )
            guardian_match = func.lower(GuardianModel.full_name).contains(
                token, autoescape=True
            )
            digits = "".join(
                char for char in query if char.isascii() and char.isdigit()
            )
            if digits and all(char in "0123456789+()- .\t" for char in query):
                phone = func.replace(GuardianModel.phone, "+", "")
                for char in "()- .":
                    phone = func.replace(phone, char, "")
                guardian_match = guardian_match | phone.contains(digits)
            matching_guardians = select(GuardianModel.family_id).where(guardian_match)
            statement = statement.where(
                FamilyModel.id.in_(matching_children)
                | FamilyModel.id.in_(matching_guardians)
            )
        return list(self._session.scalars(statement.order_by(FamilyModel.id)))

    def set_child_active(self, child_id: UUID, is_active: bool) -> bool:
        model = self._session.get(ChildModel, child_id)
        if model is None:
            return False
        model.is_active = is_active
        return True

    def set_guardian_active(self, guardian_id: UUID, is_active: bool) -> bool:
        model = self._session.get(GuardianModel, guardian_id)
        if model is None:
            return False
        model.is_active = is_active
        return True
