"""Read-only statistics based on confirmed activity, not planned assignments."""

from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID

from church_city_kids.application.volunteer_schedule import ScheduleRole


@dataclass(frozen=True)
class VolunteerStatisticsFilter:
    start_date: date
    end_date: date
    volunteer_id: UUID | None = None
    role: ScheduleRole | None = None
    room_id: UUID | None = None

    def validate(self) -> None:
        if self.end_date < self.start_date:
            raise ValueError("End date must not precede start date")
        if self.role == "reception" and self.room_id is not None:
            raise ValueError("Reception has no room")


@dataclass(frozen=True)
class VolunteerStatisticEntry:
    service_id: UUID
    service_name: str
    service_starts_at: datetime
    volunteer_id: UUID
    volunteer_name: str
    volunteer_is_active: bool
    role: ScheduleRole
    room_id: UUID | None
    room_name: str | None


@dataclass(frozen=True)
class StatisticsOption:
    id: UUID
    name: str
    is_active: bool


@dataclass
class VolunteerStatisticGroup:
    key: str
    label: str
    planned: int = 0
    confirmed: int = 0


@dataclass(frozen=True)
class VolunteerStatistics:
    start_date: date
    end_date: date
    planned_assignments: int
    confirmed_participations: int
    unique_volunteers: int
    services_with_participation: int
    by_volunteer: list[VolunteerStatisticGroup]
    by_role: list[VolunteerStatisticGroup]
    by_room: list[VolunteerStatisticGroup]
    by_month: list[VolunteerStatisticGroup]
    participations: list[VolunteerStatisticEntry]
    volunteer_options: list[StatisticsOption] = field(default_factory=list)
    room_options: list[StatisticsOption] = field(default_factory=list)


def _count(
    groups: dict[str, VolunteerStatisticGroup],
    key: str,
    label: str,
    confirmed: bool,
) -> None:
    group = groups.setdefault(key, VolunteerStatisticGroup(key, label))
    if confirmed:
        group.confirmed += 1
    else:
        group.planned += 1


def build_volunteer_statistics(
    filters: VolunteerStatisticsFilter,
    planned: list[VolunteerStatisticEntry],
    actual: list[VolunteerStatisticEntry],
    *,
    volunteer_options: list[StatisticsOption] | None = None,
    room_options: list[StatisticsOption] | None = None,
) -> VolunteerStatistics:
    filters.validate()
    volunteers: dict[str, VolunteerStatisticGroup] = {}
    roles: dict[str, VolunteerStatisticGroup] = {}
    rooms: dict[str, VolunteerStatisticGroup] = {}
    months: dict[str, VolunteerStatisticGroup] = {}

    for confirmed, entries in ((False, planned), (True, actual)):
        for item in entries:
            label = item.volunteer_name
            if not item.volunteer_is_active:
                label += " (inativo)"
            _count(volunteers, str(item.volunteer_id), label, confirmed)

            role_label = "Monitor" if item.role == "monitor" else "Recepção"
            _count(roles, item.role, role_label, confirmed)
            _count(
                rooms,
                str(item.room_id) if item.room_id is not None else "reception",
                item.room_name or "Recepção",
                confirmed,
            )
            month = item.service_starts_at.strftime("%Y-%m")
            _count(months, month, item.service_starts_at.strftime("%m/%Y"), confirmed)

    def alphabetical(
        groups: dict[str, VolunteerStatisticGroup],
    ) -> list[VolunteerStatisticGroup]:
        return sorted(
            groups.values(), key=lambda group: (group.label.casefold(), group.key)
        )

    return VolunteerStatistics(
        start_date=filters.start_date,
        end_date=filters.end_date,
        planned_assignments=len(planned),
        confirmed_participations=len(actual),
        unique_volunteers=len({item.volunteer_id for item in actual}),
        services_with_participation=len({item.service_id for item in actual}),
        by_volunteer=alphabetical(volunteers),
        by_role=alphabetical(roles),
        by_room=alphabetical(rooms),
        by_month=[months[key] for key in sorted(months)],
        participations=sorted(
            actual,
            key=lambda item: (
                item.service_starts_at,
                item.volunteer_name.casefold(),
                str(item.volunteer_id),
            ),
        ),
        volunteer_options=volunteer_options or [],
        room_options=room_options or [],
    )
