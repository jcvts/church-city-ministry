from typing import Self
from uuid import UUID

from pydantic import BaseModel, model_validator

from church_city_kids.application.volunteer_schedule import ScheduleRole


class VolunteerScheduleBody(BaseModel):
    role: ScheduleRole
    session_id: UUID | None = None

    @model_validator(mode="after")
    def validate_role_session(self) -> Self:
        if (self.role == "monitor") != (self.session_id is not None):
            raise ValueError(
                "Monitors require a session; reception belongs to the service"
            )
        return self
