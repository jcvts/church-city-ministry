"""Local initial setup and editable ministry identity."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from church_city_kids.api.dependencies import get_db_session, require_admin
from church_city_kids.domain.user import User
from church_city_kids.infrastructure.persistence.models import (
    MinistryProfileModel,
    MinistrySettingsModel,
    PagerModel,
    RecurringServiceScheduleModel,
    RoomModel,
    UserModel,
    VolunteerAssignmentModel,
    VolunteerModel,
)

router = APIRouter()


class MinistryIdentity(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    church_name: str = Field(min_length=1, max_length=120)
    ministry_name: str = Field(min_length=1, max_length=120)


class SetupStatus(MinistryIdentity):
    setup_completed: bool
    active_rooms: int
    active_recurring_services: int
    active_pagers: int
    pager_required: bool
    active_volunteers: int
    active_volunteer_accounts: int
    planned_assignments: int


class CompleteSetupBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: StrictBool


def get_profile(db: Session) -> MinistryProfileModel:
    profile = db.get(MinistryProfileModel, 1)
    if profile is None:
        # The singleton is seeded by Alembic, never by a read request.
        raise HTTPException(status_code=503, detail="Ministry profile not initialized")
    return profile


def identity(profile: MinistryProfileModel) -> MinistryIdentity:
    return MinistryIdentity(
        church_name=profile.church_name,
        ministry_name=profile.ministry_name,
    )


@router.get("/api/environment")
def get_environment(
    db: Annotated[Session, Depends(get_db_session)],
) -> dict[str, str]:
    mode = get_profile(db).environment
    if mode not in ("production", "demo"):
        raise HTTPException(status_code=503, detail="Invalid deployment environment")
    return {"environment": mode}


@router.get("/api/ministry-profile")
def get_ministry_profile(
    db: Annotated[Session, Depends(get_db_session)],
) -> MinistryIdentity:
    # Only the descriptive, non-personal identity is public for the login page.
    return identity(get_profile(db))


@router.get("/api/admin/initial-setup")
def get_setup_status(
    db: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> SetupStatus:
    profile = get_profile(db)
    settings = db.get(MinistrySettingsModel, 1)
    return SetupStatus(
        church_name=profile.church_name,
        ministry_name=profile.ministry_name,
        setup_completed=profile.setup_completed,
        active_rooms=db.scalar(
            select(func.count()).select_from(RoomModel).where(RoomModel.is_active)
        )
        or 0,
        active_recurring_services=db.scalar(
            select(func.count())
            .select_from(RecurringServiceScheduleModel)
            .where(RecurringServiceScheduleModel.is_active)
        )
        or 0,
        active_pagers=db.scalar(
            select(func.count()).select_from(PagerModel).where(PagerModel.is_active)
        )
        or 0,
        pager_required=settings.pager_required if settings is not None else False,
        active_volunteers=db.scalar(
            select(func.count())
            .select_from(VolunteerModel)
            .where(VolunteerModel.is_active)
        )
        or 0,
        active_volunteer_accounts=db.scalar(
            select(func.count())
            .select_from(UserModel)
            .where(UserModel.is_active, UserModel.role == "volunteer")
        )
        or 0,
        planned_assignments=db.scalar(
            select(func.count()).select_from(VolunteerAssignmentModel)
        )
        or 0,
    )


@router.patch("/api/admin/ministry-profile")
def update_ministry_profile(
    body: MinistryIdentity,
    db: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> MinistryIdentity:
    profile = get_profile(db)
    profile.church_name = body.church_name
    profile.ministry_name = body.ministry_name
    db.commit()
    return identity(profile)


@router.post("/api/admin/initial-setup/complete")
def complete_setup(
    body: CompleteSetupBody,
    db: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, bool]:
    if not body.confirmed:
        raise HTTPException(status_code=422, detail="Explicit confirmation required")
    profile = get_profile(db)
    profile.setup_completed = True
    db.commit()
    return {"setup_completed": True}
