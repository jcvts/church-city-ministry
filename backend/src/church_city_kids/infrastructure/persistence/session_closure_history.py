from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.application.session_closure_history import (
    ClosureAction,
    SessionClosureContext,
    SessionClosureEvent,
)
from church_city_kids.domain.user import User
from church_city_kids.infrastructure.persistence.models import (
    ServiceModel,
    SessionClosureEventModel,
    SessionModel,
)


class SqlAlchemySessionClosureHistoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def context(self, session_id: UUID) -> SessionClosureContext | None:
        result = self._session.execute(
            select(
                SessionModel.status,
                ServiceModel.starts_at,
                ServiceModel.is_cancelled,
            )
            .select_from(SessionModel)
            .join(ServiceModel, ServiceModel.id == SessionModel.service_id)
            .where(SessionModel.id == session_id)
        ).one_or_none()
        if result is None:
            return None
        status, starts_at, is_cancelled = result
        return SessionClosureContext(status.lower(), starts_at.date(), is_cancelled)

    def record(
        self,
        session_id: UUID,
        action: ClosureAction,
        actor: User,
        *,
        reason: str | None = None,
    ) -> None:
        # The caller commits the state change and this insertion together.
        self._session.add(
            SessionClosureEventModel(
                id=uuid4(),
                session_id=session_id,
                action=action,
                occurred_at=datetime.now(UTC).replace(tzinfo=None),
                user_id=actor.id,
                username=actor.username,
                reason=reason,
            )
        )

    def list_events(self, session_id: UUID) -> list[SessionClosureEvent]:
        statement = (
            select(SessionClosureEventModel)
            .where(SessionClosureEventModel.session_id == session_id)
            .order_by(
                SessionClosureEventModel.occurred_at,
                SessionClosureEventModel.id,
            )
        )
        return [
            SessionClosureEvent(
                id=item.id,
                action="closed" if item.action == "closed" else "reopened",
                occurred_at=item.occurred_at.replace(tzinfo=UTC),
                user_id=item.user_id,
                username=item.username,
                reason=item.reason,
            )
            for item in self._session.scalars(statement)
        ]
