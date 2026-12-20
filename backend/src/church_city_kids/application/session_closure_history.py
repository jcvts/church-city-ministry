"""Immutable records of operational session closures and reopenings."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from uuid import UUID

ClosureAction = Literal["closed", "reopened"]


@dataclass(frozen=True)
class SessionClosureContext:
    status: str
    service_date: date
    service_is_cancelled: bool

    def can_reopen(self, today: date) -> bool:
        return (
            self.status == "closed"
            and not self.service_is_cancelled
            and self.service_date == today
        )


@dataclass(frozen=True)
class SessionClosureEvent:
    id: UUID
    action: ClosureAction
    occurred_at: datetime
    user_id: UUID
    username: str
    reason: str | None


@dataclass(frozen=True)
class SessionClosureHistory:
    session_id: UUID
    status: str
    can_reopen: bool
    events: list[SessionClosureEvent]
