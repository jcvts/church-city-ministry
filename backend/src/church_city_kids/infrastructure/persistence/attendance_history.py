from collections import defaultdict
from datetime import UTC, datetime, time
from uuid import UUID

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from church_city_kids.application.attendance_history import (
    AttendanceHistoryItem,
    AttendanceHistoryPage,
    HistoricalPager,
    HistoryChild,
    HistoryFilters,
    HistoryOptions,
    HistoryRoom,
    HistoryService,
    attendance_status,
    historical_pager_codes,
)
from church_city_kids.infrastructure.persistence.models import (
    AttendanceModel,
    ChildModel,
    GuardianModel,
    PagerAssignmentModel,
    PagerModel,
    RoomModel,
    ServiceModel,
    SessionModel,
    UserModel,
)


def _event_timestamp(value: datetime | None) -> datetime | None:
    # Event timestamps are stored as naive UTC; schedules use local wall time.
    return value.replace(tzinfo=UTC) if value is not None else None


class SqlAlchemyAttendanceHistoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def child_exists(self, child_id: UUID) -> bool:
        return self._session.get(ChildModel, child_id) is not None

    def search_children(self, name: str) -> list[HistoryChild]:
        statement = (
            select(ChildModel)
            .where(
                func.lower(ChildModel.full_name).contains(name.lower(), autoescape=True)
            )
            .order_by(ChildModel.full_name, ChildModel.id)
            .limit(50)
        )
        return [
            HistoryChild(
                id=child.id,
                full_name=child.full_name,
                birth_date=child.birth_date,
                is_active=child.is_active,
            )
            for child in self._session.scalars(statement)
        ]

    def options(self) -> HistoryOptions:
        services = self._session.scalars(
            select(ServiceModel)
            .join(SessionModel, SessionModel.service_id == ServiceModel.id)
            .join(AttendanceModel, AttendanceModel.session_id == SessionModel.id)
            .distinct()
            .order_by(ServiceModel.starts_at.desc(), ServiceModel.id)
        ).all()
        rooms = self._session.scalars(
            select(RoomModel)
            .join(SessionModel, SessionModel.room_id == RoomModel.id)
            .join(AttendanceModel, AttendanceModel.session_id == SessionModel.id)
            .distinct()
            .order_by(RoomModel.name, RoomModel.id)
        ).all()
        return HistoryOptions(
            services=[
                HistoryService(
                    id=service.id,
                    name=service.name,
                    starts_at=service.starts_at,
                    is_cancelled=service.is_cancelled,
                )
                for service in services
            ],
            rooms=[
                HistoryRoom(id=room.id, name=room.name, is_active=room.is_active)
                for room in rooms
            ],
        )

    def list_history(
        self,
        filters: HistoryFilters,
        *,
        child_id: UUID | None = None,
        all_records: bool = False,
    ) -> AttendanceHistoryPage:
        statement = (
            select(
                AttendanceModel,
                ChildModel,
                ServiceModel,
                SessionModel,
                RoomModel,
                GuardianModel.full_name,
                UserModel.username,
            )
            .select_from(AttendanceModel)
            .join(ChildModel, ChildModel.id == AttendanceModel.child_id)
            .join(SessionModel, SessionModel.id == AttendanceModel.session_id)
            .join(ServiceModel, ServiceModel.id == SessionModel.service_id)
            .join(RoomModel, RoomModel.id == SessionModel.room_id)
            .outerjoin(
                GuardianModel,
                GuardianModel.id == AttendanceModel.checked_out_by_guardian_id,
            )
            .outerjoin(
                UserModel,
                UserModel.id == AttendanceModel.regularized_by_user_id,
            )
        )
        if child_id is not None:
            statement = statement.where(AttendanceModel.child_id == child_id)
        if filters.service_id is not None:
            statement = statement.where(ServiceModel.id == filters.service_id)
        if filters.room_id is not None:
            statement = statement.where(RoomModel.id == filters.room_id)
        if filters.start_date is not None:
            statement = statement.where(
                ServiceModel.starts_at >= datetime.combine(filters.start_date, time.min)
            )
        if filters.end_date is not None:
            statement = statement.where(
                ServiceModel.starts_at <= datetime.combine(filters.end_date, time.max)
            )

        ordered = statement.order_by(
            AttendanceModel.checked_in_at.desc(), AttendanceModel.id.desc()
        )
        if all_records:
            rows = self._session.execute(ordered).all()
            total = len(rows)
        else:
            total = (
                self._session.scalar(
                    select(func.count()).select_from(statement.subquery())
                )
                or 0
            )
            rows = self._session.execute(
                ordered.offset(filters.offset).limit(filters.limit)
            ).all()

        pairs = list({(row[1].family_id, row[2].id) for row in rows})
        assignments: dict[tuple[UUID, UUID], list[HistoricalPager]] = defaultdict(list)
        # Bound the number of SQLite query parameters for large report exports.
        for start in range(0, len(pairs), 200):
            pager_rows = self._session.execute(
                select(PagerAssignmentModel, PagerModel.code)
                .join(PagerModel, PagerModel.id == PagerAssignmentModel.pager_id)
                .where(
                    tuple_(
                        PagerAssignmentModel.family_id,
                        PagerAssignmentModel.service_id,
                    ).in_(pairs[start : start + 200])
                )
            )
            for assignment, code in pager_rows:
                assignments[assignment.family_id, assignment.service_id].append(
                    HistoricalPager(
                        code=code,
                        assigned_at=assignment.assigned_at,
                        released_at=assignment.released_at,
                    )
                )

        now = datetime.now()
        now_utc = datetime.now(UTC).replace(tzinfo=None)
        items: list[AttendanceHistoryItem] = []
        for attendance, child, service, session, room, guardian, username in rows:
            end = attendance.checked_out_at or attendance.regularized_at or now_utc
            items.append(
                AttendanceHistoryItem(
                    attendance_id=attendance.id,
                    child_id=child.id,
                    child_name=child.full_name,
                    child_birth_date=child.birth_date,
                    child_is_active=child.is_active,
                    family_id=child.family_id,
                    service_id=service.id,
                    service_name=service.name,
                    service_starts_at=service.starts_at,
                    service_is_cancelled=service.is_cancelled,
                    session_id=session.id,
                    room_id=room.id,
                    room_name=room.name,
                    room_is_active=room.is_active,
                    checked_in_at=attendance.checked_in_at.replace(tzinfo=UTC),
                    checked_out_at=_event_timestamp(attendance.checked_out_at),
                    checked_out_by_guardian_id=attendance.checked_out_by_guardian_id,
                    checked_out_by_guardian_name=guardian,
                    regularized_at=_event_timestamp(attendance.regularized_at),
                    regularized_by_user_id=attendance.regularized_by_user_id,
                    regularized_by_username=username,
                    pager_codes=historical_pager_codes(
                        assignments[child.family_id, service.id],
                        attendance.checked_in_at,
                        end,
                    ),
                    status=attendance_status(
                        checked_out_at=attendance.checked_out_at,
                        regularized_at=attendance.regularized_at,
                        service_starts_at=service.starts_at,
                        service_ends_at=service.ends_at,
                        service_is_cancelled=service.is_cancelled,
                        now=now,
                    ),
                )
            )
        return AttendanceHistoryPage(
            items=items,
            total=total,
            limit=max(total, 1) if all_records else filters.limit,
            offset=0 if all_records else filters.offset,
        )
