from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.application.volunteer_schedule import (
    ScheduleKind,
    ScheduleRole,
    ScheduleRoom,
    ScheduleService,
    ScheduleVolunteer,
    VolunteerSchedule,
)
from church_city_kids.infrastructure.persistence.models import (
    RoomModel,
    ServiceModel,
    SessionModel,
    VolunteerAssignmentModel,
    VolunteerModel,
    VolunteerParticipationModel,
)


class ScheduleNotFoundError(ValueError):
    pass


class ScheduleConflictError(ValueError):
    pass


def service_summary(service: ServiceModel) -> ScheduleService:
    return ScheduleService(
        service_id=service.id,
        name=service.name,
        starts_at=service.starts_at,
        ends_at=service.ends_at,
        is_recurring=service.recurring_schedule_id is not None,
    )


class SqlAlchemyVolunteerScheduleRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def snapshot(
        self,
        service: ServiceModel,
        can_edit_plan: bool,
        can_edit_actual: bool,
    ) -> VolunteerSchedule:
        rooms = self._session.execute(
            select(SessionModel, RoomModel.name)
            .join(RoomModel, RoomModel.id == SessionModel.room_id)
            .where(SessionModel.service_id == service.id)
            .order_by(RoomModel.name, SessionModel.id)
        ).all()
        planned = self._session.execute(
            select(VolunteerAssignmentModel, VolunteerModel)
            .join(
                VolunteerModel,
                VolunteerModel.id == VolunteerAssignmentModel.volunteer_id,
            )
            .where(VolunteerAssignmentModel.service_id == service.id)
            .order_by(VolunteerModel.full_name, VolunteerModel.id)
        ).all()
        actual = self._session.execute(
            select(VolunteerParticipationModel, VolunteerModel)
            .join(
                VolunteerModel,
                VolunteerModel.id == VolunteerParticipationModel.volunteer_id,
            )
            .where(VolunteerParticipationModel.service_id == service.id)
            .order_by(VolunteerModel.full_name, VolunteerModel.id)
        ).all()
        # Legacy room roles (Teacher, helper, None, etc.) remain in the
        # database; this screen treats a room assignment as monitor work.
        return VolunteerSchedule(
            service=service_summary(service),
            rooms=[
                ScheduleRoom(item.id, room_name, item.status.lower())
                for item, room_name in rooms
            ],
            planned=[
                ScheduleVolunteer(
                    volunteer_id=volunteer.id,
                    volunteer_name=volunteer.full_name,
                    is_active=volunteer.is_active,
                    role="monitor" if item.session_id is not None else "reception",
                    session_id=item.session_id,
                )
                for item, volunteer in planned
            ],
            actual=[
                ScheduleVolunteer(
                    volunteer_id=volunteer.id,
                    volunteer_name=volunteer.full_name,
                    is_active=volunteer.is_active,
                    role="monitor" if item.session_id is not None else "reception",
                    session_id=item.session_id,
                    confirmed_at=item.confirmed_at,
                    confirmed_by_user_id=item.confirmed_by_user_id,
                )
                for item, volunteer in actual
            ],
            can_edit_plan=can_edit_plan,
            can_edit_actual=can_edit_actual,
        )

    def _validate_target(
        self, service_id: UUID, volunteer_id: UUID, session_id: UUID | None
    ) -> None:
        volunteer = self._session.get(VolunteerModel, volunteer_id)
        if volunteer is None:
            raise ScheduleNotFoundError("Volunteer not found")
        if not volunteer.is_active:
            raise ScheduleConflictError("Volunteer is inactive")
        if session_id is not None:
            model = self._session.get(SessionModel, session_id)
            if model is None or model.service_id != service_id:
                raise ScheduleNotFoundError("Session not found in this service")
            if model.status.lower() == "cancelled":
                raise ScheduleConflictError("Session is cancelled")

    def _planned(
        self, service_id: UUID, volunteer_id: UUID
    ) -> VolunteerAssignmentModel | None:
        return self._session.scalar(
            select(VolunteerAssignmentModel).where(
                VolunteerAssignmentModel.service_id == service_id,
                VolunteerAssignmentModel.volunteer_id == volunteer_id,
            )
        )

    def _actual(
        self, service_id: UUID, volunteer_id: UUID
    ) -> VolunteerParticipationModel | None:
        return self._session.scalar(
            select(VolunteerParticipationModel).where(
                VolunteerParticipationModel.service_id == service_id,
                VolunteerParticipationModel.volunteer_id == volunteer_id,
            )
        )

    def save(
        self,
        service_id: UUID,
        volunteer_id: UUID,
        role: ScheduleRole,
        session_id: UUID | None,
        kind: ScheduleKind,
        user_id: UUID,
    ) -> None:
        if (role == "monitor") != (session_id is not None):
            raise ScheduleConflictError("Invalid role and session")
        self._validate_target(service_id, volunteer_id, session_id)
        if kind == "planned":
            planned = self._planned(service_id, volunteer_id)
            if planned is None:
                self._session.add(
                    VolunteerAssignmentModel(
                        id=uuid4(),
                        service_id=service_id,
                        volunteer_id=volunteer_id,
                        role=role,
                        session_id=session_id,
                    )
                )
            elif planned.session_id != session_id or planned.role != role:
                planned.session_id = session_id
                planned.role = role
        else:
            actual = self._actual(service_id, volunteer_id)
            now = datetime.now(UTC).replace(tzinfo=None)
            if actual is None:
                self._session.add(
                    VolunteerParticipationModel(
                        id=uuid4(),
                        service_id=service_id,
                        volunteer_id=volunteer_id,
                        role=role,
                        session_id=session_id,
                        confirmed_at=now,
                        confirmed_by_user_id=user_id,
                    )
                )
            elif actual.role != role or actual.session_id != session_id:
                actual.session_id = session_id
                actual.role = role
                actual.confirmed_at = now
                actual.confirmed_by_user_id = user_id

    def remove(self, service_id: UUID, volunteer_id: UUID, kind: ScheduleKind) -> None:
        if kind == "planned":
            planned = self._planned(service_id, volunteer_id)
            if planned is not None:
                self._session.delete(planned)
        else:
            actual = self._actual(service_id, volunteer_id)
            if actual is not None:
                self._session.delete(actual)
