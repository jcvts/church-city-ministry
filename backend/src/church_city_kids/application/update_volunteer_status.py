from dataclasses import replace
from typing import Protocol
from uuid import UUID

from church_city_kids.application.update_volunteer import VolunteerNotFoundError
from church_city_kids.domain.people import Volunteer


class UpdateVolunteerStatusRepository(Protocol):
    def get_by_id(self, volunteer_id: UUID) -> Volunteer | None: ...

    def update(self, volunteer: Volunteer) -> None: ...


def update_volunteer_status(
    volunteer_id: UUID,
    is_active: bool,
    repository: UpdateVolunteerStatusRepository,
) -> Volunteer:
    volunteer = repository.get_by_id(volunteer_id)
    if volunteer is None:
        raise VolunteerNotFoundError()

    updated = replace(volunteer, is_active=is_active)
    repository.update(updated)
    return updated
