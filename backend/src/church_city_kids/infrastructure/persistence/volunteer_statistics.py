from datetime import datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.application.volunteer_statistics import (
    StatisticsOption,
    VolunteerStatisticEntry,
    VolunteerStatistics,
    VolunteerStatisticsFilter,
    build_volunteer_statistics,
)
from church_city_kids.infrastructure.persistence.models import (
    RoomModel,
    ServiceModel,
    SessionModel,
    VolunteerAssignmentModel,
    VolunteerModel,
    VolunteerParticipationModel,
)


class SqlAlchemyVolunteerStatisticsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _entries(
        self,
        model: type[VolunteerAssignmentModel] | type[VolunteerParticipationModel],
        filters: VolunteerStatisticsFilter,
    ) -> list[VolunteerStatisticEntry]:
        statement = (
            select(
                ServiceModel.id,
                ServiceModel.name,
                ServiceModel.starts_at,
                VolunteerModel.id,
                VolunteerModel.full_name,
                VolunteerModel.is_active,
                RoomModel.id,
                RoomModel.name,
            )
            .select_from(model)
            .join(ServiceModel, ServiceModel.id == model.service_id)
            .join(VolunteerModel, VolunteerModel.id == model.volunteer_id)
            .outerjoin(
                SessionModel,
                (SessionModel.id == model.session_id)
                & (SessionModel.service_id == model.service_id),
            )
            .outerjoin(RoomModel, RoomModel.id == SessionModel.room_id)
            .where(
                ServiceModel.is_cancelled.is_(False),
                ServiceModel.starts_at
                >= datetime.combine(filters.start_date, time.min),
                ServiceModel.starts_at <= datetime.combine(filters.end_date, time.max),
            )
        )
        if filters.volunteer_id is not None:
            statement = statement.where(model.volunteer_id == filters.volunteer_id)
        if filters.role == "monitor":
            statement = statement.where(model.session_id.is_not(None))
        elif filters.role == "reception":
            statement = statement.where(model.session_id.is_(None))
        if filters.room_id is not None:
            statement = statement.where(SessionModel.room_id == filters.room_id)

        return [
            VolunteerStatisticEntry(
                service_id=service_id,
                service_name=service_name,
                service_starts_at=starts_at,
                volunteer_id=volunteer_id,
                volunteer_name=volunteer_name,
                volunteer_is_active=is_active,
                role="monitor" if room_id is not None else "reception",
                room_id=room_id,
                room_name=room_name,
            )
            for (
                service_id,
                service_name,
                starts_at,
                volunteer_id,
                volunteer_name,
                is_active,
                room_id,
                room_name,
            ) in self._session.execute(statement)
        ]

    def report(self, filters: VolunteerStatisticsFilter) -> VolunteerStatistics:
        filters.validate()
        volunteers = self._session.scalars(
            select(VolunteerModel).order_by(VolunteerModel.full_name, VolunteerModel.id)
        )
        volunteer_options = [
            StatisticsOption(item.id, item.full_name, item.is_active)
            for item in volunteers
        ]
        rooms = self._session.scalars(
            select(RoomModel).order_by(RoomModel.name, RoomModel.id)
        )
        room_options = [
            StatisticsOption(item.id, item.name, item.is_active) for item in rooms
        ]
        return build_volunteer_statistics(
            filters,
            self._entries(VolunteerAssignmentModel, filters),
            self._entries(VolunteerParticipationModel, filters),
            volunteer_options=volunteer_options,
            room_options=room_options,
        )
