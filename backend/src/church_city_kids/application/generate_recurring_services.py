from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Protocol

from church_city_kids.application.create_service import (
    CreateServiceRepository,
    CreateServiceRequest,
    create_service,
)


@dataclass(frozen=True)
class RecurringServiceSchedule:
    weekday: int | None
    starts_at: time
    ends_at: time
    name: str | None = None
    id: int | None = None
    frequency: str = "weekly"
    start_date: date | None = None
    day_of_month: int | None = None

    def occurs_on(self, target_date: date) -> bool:
        if self.start_date is not None and target_date < self.start_date:
            return False

        if self.frequency == "daily":
            return True

        if self.frequency == "weekly":
            return self.weekday == target_date.weekday()

        if self.frequency == "monthly":
            return self.day_of_month == target_date.day

        raise ValueError(f"Unsupported recurrence frequency: {self.frequency}")


class RecurringServiceRepository(CreateServiceRepository, Protocol):
    def occurrence_exists(
        self,
        schedule_id: int,
        target_date: date,
    ) -> bool: ...


def generate_recurring_services(
    target_date: date,
    schedules: list[RecurringServiceSchedule],
    repository: RecurringServiceRepository,
) -> None:
    for schedule in schedules:
        if not schedule.occurs_on(target_date):
            continue

        if schedule.id is not None and repository.occurrence_exists(
            schedule.id,
            target_date,
        ):
            continue

        starts_at = datetime.combine(target_date, schedule.starts_at)
        ends_at = datetime.combine(target_date, schedule.ends_at)

        create_service(
            CreateServiceRequest(
                name=schedule.name or f"Culto {target_date:%d/%m/%Y}",
                starts_at=starts_at,
                ends_at=ends_at,
                recurring_schedule_id=schedule.id,
            ),
            repository,
        )
