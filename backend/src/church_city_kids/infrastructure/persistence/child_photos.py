from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.models import ChildPhotoModel


class SqlAlchemyChildPhotoRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, child_id: UUID) -> bytes | None:
        model = self._session.get(ChildPhotoModel, child_id)
        return model.image_jpeg if model is not None else None

    def replace(self, child_id: UUID, image: bytes, user_id: UUID) -> None:
        self._session.flush()
        model = self._session.get(ChildPhotoModel, child_id)
        now = datetime.now(UTC).replace(tzinfo=None)
        if model is None:
            self._session.add(
                ChildPhotoModel(
                    child_id=child_id,
                    image_jpeg=image,
                    consent_recorded_at=now,
                    consent_recorded_by_user_id=user_id,
                )
            )
        else:
            model.image_jpeg = image
            model.consent_recorded_at = now
            model.consent_recorded_by_user_id = user_id

    def remove(self, child_id: UUID) -> None:
        model = self._session.get(ChildPhotoModel, child_id)
        if model is not None:
            self._session.delete(model)
