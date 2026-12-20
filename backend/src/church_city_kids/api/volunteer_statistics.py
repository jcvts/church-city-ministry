from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from church_city_kids.api.dependencies import get_db_session, require_admin
from church_city_kids.application.volunteer_schedule import ScheduleRole
from church_city_kids.application.volunteer_statistics import (
    VolunteerStatistics,
    VolunteerStatisticsFilter,
)
from church_city_kids.domain.user import User
from church_city_kids.infrastructure.persistence.volunteer_statistics import (
    SqlAlchemyVolunteerStatisticsRepository,
)

router = APIRouter()


@router.get("/api/admin/volunteer-statistics")
def volunteer_statistics_endpoint(
    start_date: date,
    end_date: date,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
    volunteer_id: UUID | None = None,
    role: ScheduleRole | None = None,
    room_id: UUID | None = None,
) -> VolunteerStatistics:
    filters = VolunteerStatisticsFilter(
        start_date, end_date, volunteer_id, role, room_id
    )
    try:
        filters.validate()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return SqlAlchemyVolunteerStatisticsRepository(db_session).report(filters)
