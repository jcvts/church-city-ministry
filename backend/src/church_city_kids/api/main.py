from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from threading import Lock
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from church_city_kids.api.dependencies import (
    engine,
    get_db_session,
    get_jwt_token_service,
    require_admin,
    require_bearer_token,
)
from church_city_kids.api.ministry_setup import router as ministry_setup_router
from church_city_kids.api.schemas import (
    AddChildGuardianBody,
    AddChildGuardianResponse,
    AssignVolunteerBody,
    AssignVolunteerResponse,
    ChangePasswordBody,
    CheckInBody,
    CheckInResponse,
    CheckOutBody,
    CheckOutResponse,
    ChildDetailsResponse,
    ChildPhotoBody,
    ChildResponse,
    ConfirmPagerReturnBody,
    CreateFamilyBody,
    CreatePagerBody,
    CreatePagerResponse,
    CreateRecurringServiceScheduleBody,
    CreateRoomBody,
    CreateRoomResponse,
    CreateServiceBody,
    CreateServiceResponse,
    CreateSessionBody,
    CreateSessionResponse,
    CreateUserBody,
    CreateUserResponse,
    CreateVolunteerBody,
    CreateVolunteerResponse,
    FamilyChildBody,
    FamilyGuardianBody,
    FamilyGuardianPermissionsBody,
    FamilyMemberStatusBody,
    GuardianDetailResponse,
    ListPagerResponse,
    ListUserResponse,
    ListVolunteerAssignmentResponse,
    ListVolunteerResponse,
    LoginBody,
    LoginResponse,
    PagerInventoryResponse,
    RegisterChildBody,
    RegisterChildResponse,
    RegularizeAttendancesBody,
    ResetUserPasswordBody,
    RoomResponse,
    UpdateChildBody,
    UpdateChildGuardianBody,
    UpdateFamilyBody,
    UpdateGuardianBody,
    UpdateMinistrySettingsBody,
    UpdatePagerStatusBody,
    UpdateRecurringServiceScheduleBody,
    UpdateRoomBody,
    UpdateUserProfileBody,
    UpdateUserStatusBody,
    UpdateUserStatusResponse,
    UpdateVolunteerBody,
    UpdateVolunteerStatusBody,
)
from church_city_kids.api.session_closure import ReopenSessionBody
from church_city_kids.api.volunteer_schedule import VolunteerScheduleBody
from church_city_kids.api.volunteer_statistics import (
    router as volunteer_statistics_router,
)
from church_city_kids.application.add_child_guardian import (
    AddChildGuardianRequest,
    GuardianNotFoundError,
    add_child_guardian,
)
from church_city_kids.application.add_child_guardian import (
    ChildNotFoundError as AddGuardianChildNotFoundError,
)
from church_city_kids.application.assign_volunteer import (
    AssignVolunteerRequest,
    assign_volunteer,
)
from church_city_kids.application.assign_volunteer import (
    SessionNotFoundError as AssignVolunteerSessionNotFoundError,
)
from church_city_kids.application.assign_volunteer import (
    VolunteerNotFoundError as AssignVolunteerNotFoundError,
)
from church_city_kids.application.attendance_history import (
    AttendanceHistoryPage,
    HistoryChild,
    HistoryFilters,
    HistoryOptions,
)
from church_city_kids.application.attendance_regularization import (
    PendingAttendanceReport,
    ReceptionServiceNotFoundError,
    RegularizationConflictError,
    confirm_previous_pager_return,
    get_pending_attendances,
    regularize_pending_attendances,
)
from church_city_kids.application.attendance_reports import (
    HistoryStatistics,
    ReportTooLargeError,
    build_statistics,
    export_csv,
    export_xlsx,
)
from church_city_kids.application.authenticate_user import authenticate_user
from church_city_kids.application.change_password import (
    InvalidCurrentPasswordError,
    change_password,
)
from church_city_kids.application.change_password import (
    UserNotFoundError as ChangePasswordUserNotFoundError,
)
from church_city_kids.application.check_in import (
    CheckInRequest,
    ChildNotFoundError,
    PagerRequiredError,
    PendingAttendanceError,
    SessionNotFoundError,
)
from church_city_kids.application.check_in import (
    PagerNotFoundError as CheckInPagerNotFoundError,
)
from church_city_kids.application.check_in_routing import (
    RoomRedirectConflictError,
    RoomRedirectRequiredError,
    check_in_with_room_redirect,
)
from church_city_kids.application.check_out import (
    AttendanceNotFoundError,
    CheckOutBeforePagerAssignmentError,
    CheckOutRequest,
    check_out_child,
)
from church_city_kids.application.child_photos import (
    InvalidChildPhotoError,
    normalize_child_photo,
)
from church_city_kids.application.create_pager import (
    CreatePagerRequest,
    create_pager,
)
from church_city_kids.application.create_room import (
    CreateRoomRequest,
    create_room,
)
from church_city_kids.application.create_service import (
    CreateServiceRequest,
    RoomAgeRangeNotConfiguredError,
    create_service,
)
from church_city_kids.application.create_session import (
    CreateSessionRequest,
    RoomNotFoundError,
    ServiceNotFoundError,
    create_session,
)
from church_city_kids.application.create_user import (
    CreateUserRequest,
    UsernameAlreadyExistsError,
    create_user,
)
from church_city_kids.application.create_volunteer import (
    CreateVolunteerRequest,
    create_volunteer,
)
from church_city_kids.application.family_management import (
    FamilyChildInput,
    FamilyGuardianInput,
    FamilyManagementConflictError,
    FamilyManagementNotFoundError,
    FamilyProfile,
    add_family_child,
    add_family_guardian,
    create_family_with_child_ids,
    get_family_profile,
    search_families,
    update_family_guardian_permissions,
)
from church_city_kids.application.generate_recurring_services import (
    RecurringServiceSchedule,
    generate_recurring_services,
)
from church_city_kids.application.get_child_attendance_history import (
    get_child_attendance_history,
)
from church_city_kids.application.get_child_details import get_child_details
from church_city_kids.application.get_family_details import (
    get_family_details,
)
from church_city_kids.application.get_guardian_details import (
    get_guardian_details,
)
from church_city_kids.application.list_children import list_children
from church_city_kids.application.list_families import list_families
from church_city_kids.application.list_guardians import list_guardians
from church_city_kids.application.list_pager_inventory import (
    list_pager_inventory,
)
from church_city_kids.application.list_pagers import (
    ServiceNotFoundError as ListPagersServiceNotFoundError,
)
from church_city_kids.application.list_pagers import (
    list_pagers,
)
from church_city_kids.application.list_rooms import list_rooms
from church_city_kids.application.list_service_attendances import (
    list_service_attendances,
)
from church_city_kids.application.list_users import list_users
from church_city_kids.application.list_volunteer_assignments import (
    ServiceNotFoundError as ListVolunteerAssignmentsServiceNotFoundError,
)
from church_city_kids.application.list_volunteer_assignments import (
    list_volunteer_assignments,
)
from church_city_kids.application.list_volunteers import list_volunteers
from church_city_kids.application.manage_session import (
    SessionNotFoundError as ManageSessionNotFoundError,
)
from church_city_kids.application.manage_session import (
    close_session,
    open_session,
    reopen_session,
)
from church_city_kids.application.registration import (
    RegisterChildRequest,
    register_child,
)
from church_city_kids.application.remove_child_guardian import (
    ChildGuardianNotFoundError as RemoveChildGuardianNotFoundError,
)
from church_city_kids.application.remove_child_guardian import (
    RemoveChildGuardianRequest,
    remove_child_guardian,
)
from church_city_kids.application.remove_volunteer_assignment import (
    VolunteerAssignmentNotFoundError,
    remove_volunteer_assignment,
)
from church_city_kids.application.session_closure_history import (
    SessionClosureHistory,
)
from church_city_kids.application.update_child import (
    ChildNotFoundError as UpdateChildNotFoundError,
)
from church_city_kids.application.update_child import (
    UpdateChildRequest,
    update_child,
)
from church_city_kids.application.update_child_guardian import (
    ChildGuardianNotFoundError,
    UpdateChildGuardianRequest,
    update_child_guardian,
)
from church_city_kids.application.update_family import (
    FamilyNotFoundError as UpdateFamilyNotFoundError,
)
from church_city_kids.application.update_family import (
    UpdateFamilyRequest,
    update_family,
)
from church_city_kids.application.update_guardian import (
    GuardianNotFoundError as UpdateGuardianNotFoundError,
)
from church_city_kids.application.update_guardian import (
    UpdateGuardianRequest,
    update_guardian,
)
from church_city_kids.application.update_pager_status import (
    PagerHasActiveAssignmentError,
    PagerNotFoundError,
    UpdatePagerStatusRequest,
    update_pager_status,
)
from church_city_kids.application.update_room import (
    RoomNotFoundError as UpdateRoomNotFoundError,
)
from church_city_kids.application.update_room import (
    UpdateRoomRequest,
    update_room,
)
from church_city_kids.application.update_user_status import (
    UserNotFoundError,
    update_user_status,
)
from church_city_kids.application.update_volunteer import (
    UpdateVolunteerRequest,
    update_volunteer,
)
from church_city_kids.application.update_volunteer import (
    VolunteerNotFoundError as UpdateVolunteerNotFoundError,
)
from church_city_kids.application.update_volunteer_status import (
    update_volunteer_status,
)
from church_city_kids.application.user_management import (
    UserManagementConflictError,
    authorize_user_status_change,
    reset_user_password,
    update_user_profile,
)
from church_city_kids.application.volunteer_schedule import (
    InvalidPlanningWindowError,
    ScheduleKind,
    ScheduleService,
    VolunteerSchedule,
    can_edit_schedule,
    dates_to_materialize,
)
from church_city_kids.domain.errors import (
    AttendanceAlreadyCheckedOutError,
    CheckOutBeforeCheckInError,
    ChildAgeOutOfRangeError,
    ChildAlreadyCheckedInError,
    ChildInactiveError,
    DuplicateChildGuardianError,
    FamilyInactiveError,
    GuardianNotAuthorizedForPickupError,
    InvalidAgeRangeError,
    InvalidSessionStatusTransitionError,
    PagerAlreadyAssignedError,
    PagerCodeAlreadyExistsError,
    PagerInactiveError,
    RoomAlreadyAssignedInServiceError,
    RoomInactiveError,
    RoomNameAlreadyExistsError,
    SessionHasActiveAttendancesError,
    SessionNotOpenError,
    VolunteerAlreadyAssignedInServiceError,
    VolunteerInactiveError,
)
from church_city_kids.domain.user import User
from church_city_kids.infrastructure.persistence.attendance_history import (
    SqlAlchemyAttendanceHistoryRepository,
)
from church_city_kids.infrastructure.persistence.automatic_backup import (
    AutomaticBackupManager,
)
from church_city_kids.infrastructure.persistence.child_photos import (
    SqlAlchemyChildPhotoRepository,
)
from church_city_kids.infrastructure.persistence.database_config import (
    get_database_path,
)
from church_city_kids.infrastructure.persistence.models import (
    ChildModel,
    RecurringServiceScheduleModel,
    ServiceModel,
    SessionModel,
)
from church_city_kids.infrastructure.persistence.recurring_service_availability import (
    update_occurrence_availability,
)
from church_city_kids.infrastructure.persistence.repositories import (
    SqlAlchemyAddChildGuardianRepository,
    SqlAlchemyAssignVolunteerRepository,
    SqlAlchemyAttendanceRegularizationRepository,
    SqlAlchemyCheckInRepository,
    SqlAlchemyCheckOutRepository,
    SqlAlchemyChildAttendanceHistoryRepository,
    SqlAlchemyCreatePagerRepository,
    SqlAlchemyCreateRoomRepository,
    SqlAlchemyCreateServiceRepository,
    SqlAlchemyCreateSessionRepository,
    SqlAlchemyFamilyManagementRepository,
    SqlAlchemyGetChildDetailsRepository,
    SqlAlchemyGetFamilyDetailsRepository,
    SqlAlchemyGetGuardianDetailsRepository,
    SqlAlchemyListChildrenRepository,
    SqlAlchemyListFamiliesRepository,
    SqlAlchemyListGuardiansRepository,
    SqlAlchemyListPagerInventoryRepository,
    SqlAlchemyListPagersRepository,
    SqlAlchemyListRoomsRepository,
    SqlAlchemyListVolunteerAssignmentsRepository,
    SqlAlchemyManageSessionRepository,
    SqlAlchemyMinistrySettingsRepository,
    SqlAlchemyRegistrationRepository,
    SqlAlchemyRemoveChildGuardianRepository,
    SqlAlchemyRemoveVolunteerAssignmentRepository,
    SqlAlchemyServiceAttendanceRepository,
    SqlAlchemyUpdateChildGuardianRepository,
    SqlAlchemyUpdateChildRepository,
    SqlAlchemyUpdateFamilyRepository,
    SqlAlchemyUpdateGuardianRepository,
    SqlAlchemyUpdatePagerStatusRepository,
    SqlAlchemyUpdateRoomRepository,
    SqlAlchemyUserRepository,
    SqlAlchemyVolunteerRepository,
)
from church_city_kids.infrastructure.persistence.session_closure_history import (
    SqlAlchemySessionClosureHistoryRepository,
)
from church_city_kids.infrastructure.persistence.volunteer_schedule import (
    ScheduleConflictError,
    ScheduleNotFoundError,
    SqlAlchemyVolunteerScheduleRepository,
    service_summary,
)
from church_city_kids.infrastructure.security.config import get_jwt_secret_key
from church_city_kids.infrastructure.security.jwt_tokens import JwtTokenService
from church_city_kids.infrastructure.security.passwords import PasswordHasher

_recurring_service_generation_lock = Lock()
_user_management_lock = Lock()


def generate_services_for_date(
    db_session: Session,
    target_date: date,
) -> None:
    schedules = db_session.scalars(
        select(RecurringServiceScheduleModel).where(
            RecurringServiceScheduleModel.is_active.is_(True),
        )
    ).all()

    if not schedules:
        return

    recurring_schedules = [
        RecurringServiceSchedule(
            id=schedule.id,
            name=schedule.name,
            weekday=schedule.weekday,
            starts_at=schedule.starts_at,
            ends_at=schedule.ends_at,
            frequency=schedule.frequency,
            start_date=schedule.start_date,
            day_of_month=schedule.day_of_month,
        )
        for schedule in schedules
    ]

    repository = SqlAlchemyCreateServiceRepository(db_session)

    generate_recurring_services(
        target_date,
        recurring_schedules,
        repository,
    )


def generate_todays_services(
    engine: Engine,
    target_date: date,
) -> None:
    with _recurring_service_generation_lock:
        with Session(engine) as db_session:
            try:
                generate_services_for_date(
                    db_session,
                    target_date,
                )
                db_session.commit()
            except Exception:
                db_session.rollback()
                raise


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    get_jwt_secret_key()

    backup_manager = getattr(app.state, "backup_manager", None)

    if backup_manager is None:
        database_path = get_database_path()

        backup_manager = AutomaticBackupManager(
            database_path=database_path,
            backup_directory=database_path.parent / "backups",
        )

    backup_manager.start()

    try:
        generate_todays_services(
            engine,
            date.today(),
        )
        yield
    finally:
        backup_manager.stop()


app = FastAPI(
    title="Church City Kids API",
    version="0.1.0",
    lifespan=lifespan,
)


app.include_router(volunteer_statistics_router)
app.include_router(ministry_setup_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


def _prepare_child_photo(photo: ChildPhotoBody | None) -> bytes | None:
    if photo is None:
        return None
    return normalize_child_photo(photo.image_base64, photo.consent_confirmed)


@app.get("/api/children/{child_id}/photo", response_class=Response)
def get_child_photo_endpoint(
    child_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> Response:
    photo = SqlAlchemyChildPhotoRepository(session).get(child_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Child photo not found")
    return Response(
        content=photo,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.post(
    "/api/children",
    response_model=RegisterChildResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_child_endpoint(
    body: RegisterChildBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> RegisterChildResponse:
    repository = SqlAlchemyRegistrationRepository(session)

    try:
        photo = _prepare_child_photo(body.photo)
        result = register_child(
            RegisterChildRequest(
                child_name=body.child_name,
                birth_date=body.birth_date,
                guardian_name=body.guardian_name,
                guardian_phone=body.guardian_phone,
                relationship=body.relationship,
            ),
            repository,
        )

        if photo is not None:
            SqlAlchemyChildPhotoRepository(session).replace(
                result.child_id, photo, _auth.id
            )

        session.commit()

    except ValueError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    except Exception:
        session.rollback()
        raise

    return RegisterChildResponse(
        family_id=result.family_id,
        child_id=result.child_id,
        guardian_id=result.guardian_id,
    )


@app.get(
    "/api/children",
    response_model=list[ChildResponse],
)
def list_children_endpoint(
    name: str,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> list[ChildResponse]:
    repository = SqlAlchemyListChildrenRepository(session)

    result = list_children(repository, name=name)

    return [
        ChildResponse(
            id=child.id,
            family_id=child.family_id,
            full_name=child.full_name,
            birth_date=child.birth_date,
        )
        for child in result
    ]


@app.get(
    "/api/children/{child_id}",
    response_model=ChildDetailsResponse,
)
def get_child_details_endpoint(
    child_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> ChildDetailsResponse:
    repository = SqlAlchemyGetChildDetailsRepository(session)

    result = get_child_details(repository, child_id=child_id)

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Child not found",
        )

    return ChildDetailsResponse(
        id=result.id,
        family_id=result.family_id,
        full_name=result.full_name,
        birth_date=result.birth_date,
        guardians=[
            GuardianDetailResponse(
                id=guardian.id,
                full_name=guardian.full_name,
                phone=guardian.phone,
                relationship=guardian.relationship,
                authorized_pickup=guardian.authorized_pickup,
                is_active=guardian.is_active,
            )
            for guardian in result.guardians
        ],
    )


@app.get("/api/children/{child_id}/attendance")
def get_child_attendance_history_endpoint(
    child_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> list[dict[str, str | None]]:
    child = SqlAlchemyGetChildDetailsRepository(session).get_child(child_id)

    if child is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Child not found",
        )

    repository = SqlAlchemyChildAttendanceHistoryRepository(session)
    history = get_child_attendance_history(child_id, repository)

    return [
        {
            "attendance_id": str(item.attendance_id),
            "child_id": str(item.child_id),
            "service_name": item.service_name,
            "service_starts_at": item.service_starts_at.isoformat(),
            "room_name": item.room_name,
            "checked_in_at": item.checked_in_at.isoformat(),
            "checked_out_at": (
                item.checked_out_at.isoformat()
                if item.checked_out_at is not None
                else None
            ),
            "checked_out_by_guardian_name": item.checked_out_by_guardian_name,
            **(
                {
                    "regularized_at": item.regularized_at.isoformat(),
                    "regularized_by_user_id": str(item.regularized_by_user_id),
                }
                if item.regularized_at is not None
                else {}
            ),
        }
        for item in history
    ]


def _history_filters(
    start_date: date | None = None,
    end_date: date | None = None,
    service_id: UUID | None = None,
    room_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> HistoryFilters:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=422, detail="Start date must be on or before end date"
        )
    return HistoryFilters(
        start_date=start_date,
        end_date=end_date,
        service_id=service_id,
        room_id=room_id,
        limit=limit,
        offset=offset,
    )


@app.get("/api/attendance-history/children")
def search_attendance_history_children_endpoint(
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
    name: Annotated[str, Query(min_length=2, max_length=200)],
) -> list[HistoryChild]:
    name = name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=422, detail="Enter at least two characters")
    return SqlAlchemyAttendanceHistoryRepository(session).search_children(name)


@app.get("/api/children/{child_id}/attendance-history")
def individual_attendance_history_endpoint(
    child_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
    filters: Annotated[HistoryFilters, Depends(_history_filters)],
) -> AttendanceHistoryPage:
    repository = SqlAlchemyAttendanceHistoryRepository(session)
    if not repository.child_exists(child_id):
        raise HTTPException(status_code=404, detail="Child not found")
    return repository.list_history(filters, child_id=child_id)


@app.get("/api/admin/attendance-history")
def consolidated_attendance_history_endpoint(
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
    filters: Annotated[HistoryFilters, Depends(_history_filters)],
    child_id: UUID | None = None,
) -> AttendanceHistoryPage:
    return SqlAlchemyAttendanceHistoryRepository(session).list_history(
        filters, child_id=child_id
    )


@app.get("/api/admin/attendance-history/options")
def attendance_history_options_endpoint(
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> HistoryOptions:
    return SqlAlchemyAttendanceHistoryRepository(session).options()


@app.get("/api/admin/attendance-history/statistics")
def attendance_history_statistics_endpoint(
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
    filters: Annotated[HistoryFilters, Depends(_history_filters)],
    child_id: UUID | None = None,
) -> HistoryStatistics:
    history = SqlAlchemyAttendanceHistoryRepository(session).list_history(
        filters, child_id=child_id, all_records=True
    )
    return build_statistics(history.items)


@app.get("/api/admin/attendance-history/export", response_class=Response)
def attendance_history_export_endpoint(
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
    filters: Annotated[HistoryFilters, Depends(_history_filters)],
    format: Literal["csv", "xlsx"] = "csv",
    child_id: UUID | None = None,
) -> Response:
    history = SqlAlchemyAttendanceHistoryRepository(session).list_history(
        filters, child_id=child_id, all_records=True
    )
    if format == "csv":
        content = export_csv(history.items)
        media_type = "text/csv"
    else:
        try:
            content = export_xlsx(history.items)
        except ReportTooLargeError as exc:
            raise HTTPException(
                status_code=422, detail="Select a smaller period for Excel export"
            ) from exc
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="presencas.{format}"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/families")
def list_families_endpoint(
    name: str,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> list[dict[str, str | bool]]:
    repository = SqlAlchemyListFamiliesRepository(session)

    families = list_families(
        repository,
        name=name,
    )

    return [
        {
            "id": str(family.id),
            "is_active": family.is_active,
        }
        for family in families
    ]


@contextmanager
def _family_management_transaction(session: Session) -> Iterator[None]:
    try:
        yield
        session.commit()
    except FamilyManagementNotFoundError as exc:
        session.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FamilyManagementConflictError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        session.rollback()
        raise


@app.get("/api/families/search")
def search_families_endpoint(
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
    q: str = "",
) -> list[FamilyProfile]:
    return search_families(SqlAlchemyFamilyManagementRepository(session), q)


@app.post("/api/families", status_code=status.HTTP_201_CREATED)
def create_family_endpoint(
    body: CreateFamilyBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> FamilyProfile:
    repository = SqlAlchemyFamilyManagementRepository(session)
    with _family_management_transaction(session):
        photos = [_prepare_child_photo(item.photo) for item in body.children]
        result, child_ids = create_family_with_child_ids(
            repository,
            [
                FamilyChildInput(item.full_name, item.birth_date)
                for item in body.children
            ],
            [FamilyGuardianInput(**item.model_dump()) for item in body.guardians],
        )
        photo_repository = SqlAlchemyChildPhotoRepository(session)
        for child_id, photo in zip(child_ids, photos, strict=True):
            if photo is not None:
                photo_repository.replace(child_id, photo, _auth.id)
    return result


@app.post("/api/families/{family_id}/children", status_code=status.HTTP_201_CREATED)
def add_family_child_endpoint(
    family_id: UUID,
    body: FamilyChildBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> ChildResponse:
    repository = SqlAlchemyFamilyManagementRepository(session)
    with _family_management_transaction(session):
        photo = _prepare_child_photo(body.photo)
        child = add_family_child(
            repository,
            family_id,
            FamilyChildInput(body.full_name, body.birth_date),
        )
        if photo is not None:
            SqlAlchemyChildPhotoRepository(session).replace(child.id, photo, _auth.id)
    return ChildResponse(
        id=child.id,
        family_id=child.family_id,
        full_name=child.full_name,
        birth_date=child.birth_date,
    )


@app.post("/api/families/{family_id}/guardians", status_code=status.HTTP_201_CREATED)
def add_family_guardian_endpoint(
    family_id: UUID,
    body: FamilyGuardianBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, UUID]:
    repository = SqlAlchemyFamilyManagementRepository(session)
    with _family_management_transaction(session):
        guardian_id = add_family_guardian(
            repository,
            family_id,
            FamilyGuardianInput(**body.model_dump()),
        )
    return {"guardian_id": guardian_id}


@app.patch("/api/families/{family_id}/guardians/{guardian_id}/permissions")
def update_family_guardian_permissions_endpoint(
    family_id: UUID,
    guardian_id: UUID,
    body: FamilyGuardianPermissionsBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, str]:
    repository = SqlAlchemyFamilyManagementRepository(session)
    with _family_management_transaction(session):
        update_family_guardian_permissions(
            repository,
            family_id,
            guardian_id,
            authorized_pickup=body.authorized_pickup,
            relationship=body.relationship,
            update_relationship="relationship" in body.model_fields_set,
        )
    return {"status": "updated"}


@app.patch("/api/admin/children/{child_id}/status")
def update_family_child_status_endpoint(
    child_id: UUID,
    body: FamilyMemberStatusBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, str]:
    repository = SqlAlchemyFamilyManagementRepository(session)
    with _family_management_transaction(session):
        if not repository.set_child_active(child_id, body.is_active):
            raise FamilyManagementNotFoundError("Child not found")
    return {"status": "updated"}


@app.patch("/api/admin/guardians/{guardian_id}/status")
def update_family_guardian_status_endpoint(
    guardian_id: UUID,
    body: FamilyMemberStatusBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, str]:
    repository = SqlAlchemyFamilyManagementRepository(session)
    with _family_management_transaction(session):
        if not repository.set_guardian_active(guardian_id, body.is_active):
            raise FamilyManagementNotFoundError("Guardian not found")
    return {"status": "updated"}


@app.get("/api/families/{family_id}")
def get_family_details_endpoint(
    family_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
    include_permissions: bool = False,
) -> dict[str, object]:
    if include_permissions:
        try:
            return asdict(
                get_family_profile(
                    SqlAlchemyFamilyManagementRepository(session), family_id
                )
            )
        except FamilyManagementNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    repository = SqlAlchemyGetFamilyDetailsRepository(session)

    family = get_family_details(
        repository,
        family_id=family_id,
    )

    if family is None:
        raise HTTPException(
            status_code=404,
            detail="Family not found",
        )

    return {
        "id": str(family.id),
        "is_active": family.is_active,
        "children": [
            {
                "id": str(child.id),
                "full_name": child.full_name,
                "birth_date": child.birth_date.isoformat(),
                "is_active": child.is_active,
            }
            for child in family.children
        ],
        "guardians": [
            {
                "id": str(guardian.id),
                "full_name": guardian.full_name,
                "phone": guardian.phone,
                "is_active": guardian.is_active,
            }
            for guardian in family.guardians
        ],
    }


@app.patch("/api/families/{family_id}", status_code=status.HTTP_200_OK)
def update_family_endpoint(
    family_id: UUID,
    body: UpdateFamilyBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, str]:
    repository = SqlAlchemyUpdateFamilyRepository(session)

    try:
        update_family(
            UpdateFamilyRequest(
                family_id=family_id,
                is_active=body.is_active,
            ),
            repository,
        )
        session.commit()

    except UpdateFamilyNotFoundError as exc:
        session.rollback()
        raise HTTPException(
            status_code=404,
            detail="Family not found",
        ) from exc

    except Exception:
        session.rollback()
        raise

    return {"status": "updated"}


@app.get("/api/guardians")
def list_guardians_endpoint(
    name: str,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> list[dict[str, object]]:
    repository = SqlAlchemyListGuardiansRepository(session)

    guardians = list_guardians(
        repository,
        name=name,
    )

    return [
        {
            "id": str(guardian.id),
            "family_id": str(guardian.family_id),
            "full_name": guardian.full_name,
            "phone": guardian.phone,
            "is_active": guardian.is_active,
        }
        for guardian in guardians
    ]


@app.get("/api/guardians/{guardian_id}")
def get_guardian_details_endpoint(
    guardian_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, object]:
    repository = SqlAlchemyGetGuardianDetailsRepository(session)

    guardian = get_guardian_details(
        repository,
        guardian_id=guardian_id,
    )

    if guardian is None:
        raise HTTPException(
            status_code=404,
            detail="Guardian not found",
        )

    return {
        "id": str(guardian.id),
        "family_id": str(guardian.family_id),
        "full_name": guardian.full_name,
        "phone": guardian.phone,
        "is_active": guardian.is_active,
        "children": [
            {
                "id": str(child.id),
                "family_id": str(child.family_id),
                "full_name": child.full_name,
                "birth_date": child.birth_date.isoformat(),
                "is_active": child.is_active,
                "relationship": child.relationship,
                "authorized_pickup": child.authorized_pickup,
            }
            for child in guardian.children
        ],
    }


@app.post(
    "/api/children/{child_id}/guardians",
    response_model=AddChildGuardianResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_child_guardian_endpoint(
    child_id: UUID,
    body: AddChildGuardianBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> AddChildGuardianResponse:
    repository = SqlAlchemyAddChildGuardianRepository(session)

    try:
        result = add_child_guardian(
            AddChildGuardianRequest(
                child_id=child_id,
                guardian_id=body.guardian_id,
                full_name=body.full_name,
                phone=body.phone,
                relationship=body.relationship,
                authorized_pickup=body.authorized_pickup,
            ),
            repository,
        )
        session.commit()

    except AddGuardianChildNotFoundError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Child not found",
        ) from exc

    except GuardianNotFoundError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Guardian not found",
        ) from exc

    except DuplicateChildGuardianError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Guardian already linked to child",
        ) from exc

    except Exception:
        session.rollback()
        raise

    return AddChildGuardianResponse(link_id=result.link_id)


@app.patch(
    "/api/children/{child_id}/guardians/{guardian_id}",
    status_code=status.HTTP_200_OK,
)
def update_child_guardian_endpoint(
    child_id: UUID,
    guardian_id: UUID,
    body: UpdateChildGuardianBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, str]:
    repository = SqlAlchemyUpdateChildGuardianRepository(session)

    updates = body.model_dump(exclude_unset=True)

    try:
        update_child_guardian(
            UpdateChildGuardianRequest(
                child_id=child_id,
                guardian_id=guardian_id,
                **updates,
            ),
            repository,
        )
        session.commit()

    except ChildGuardianNotFoundError as exc:
        session.rollback()
        raise HTTPException(
            status_code=404,
            detail="Child guardian link not found",
        ) from exc

    except Exception:
        session.rollback()
        raise

    return {"status": "updated"}


@app.delete(
    "/api/children/{child_id}/guardians/{guardian_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_child_guardian_endpoint(
    child_id: UUID,
    guardian_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> None:
    repository = SqlAlchemyRemoveChildGuardianRepository(session)

    try:
        remove_child_guardian(
            RemoveChildGuardianRequest(
                child_id=child_id,
                guardian_id=guardian_id,
            ),
            repository,
        )
        session.commit()

    except RemoveChildGuardianNotFoundError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Child guardian link not found",
        ) from exc

    except Exception:
        session.rollback()
        raise


def _ensure_service_available(session: Session, service_id: UUID) -> None:
    service = session.get(ServiceModel, service_id)
    if service is not None and service.is_cancelled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Service is cancelled",
        )


def _ensure_session_service_available(session: Session, session_id: UUID) -> None:
    session_model = session.get(SessionModel, session_id)
    if session_model is not None:
        _ensure_service_available(session, session_model.service_id)


def _volunteer_schedule_service(db_session: Session, service_id: UUID) -> ServiceModel:
    service = db_session.get(ServiceModel, service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found")
    if service.is_cancelled:
        raise HTTPException(status_code=409, detail="Service is cancelled")
    return service


def _require_schedule_edit(
    service: ServiceModel, user: User, kind: ScheduleKind
) -> None:
    today = date.today()
    service_date = service.starts_at.date()
    if can_edit_schedule(service_date, today, user.role, kind):
        return
    if kind == "actual" and service_date > today:
        raise HTTPException(
            status_code=409, detail="Future participation cannot be confirmed"
        )
    if kind == "planned" and service_date < today:
        raise HTTPException(status_code=409, detail="Past schedule is read-only")
    raise HTTPException(status_code=403, detail="Admin access required")


@app.get("/api/admin/volunteer-schedule/services")
def list_volunteer_schedule_services_endpoint(
    start_date: date,
    end_date: date,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> list[ScheduleService]:
    try:
        dates = dates_to_materialize(start_date, end_date, date.today())
    except InvalidPlanningWindowError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Same generation mechanism and lock used for today's services.
    with _recurring_service_generation_lock:
        try:
            for target_date in dates:
                generate_services_for_date(db_session, target_date)
            db_session.commit()
        except RoomAgeRangeNotConfiguredError as exc:
            db_session.rollback()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception:
            db_session.rollback()
            raise

    services = db_session.scalars(
        select(ServiceModel)
        .where(
            ServiceModel.is_cancelled.is_(False),
            ServiceModel.starts_at >= datetime.combine(start_date, time.min),
            ServiceModel.starts_at <= datetime.combine(end_date, time.max),
        )
        .order_by(ServiceModel.starts_at, ServiceModel.id)
    ).all()
    return [service_summary(service) for service in services]


@app.get("/api/services/{service_id}/volunteer-schedule")
def get_volunteer_schedule_endpoint(
    service_id: UUID,
    db_session: Annotated[Session, Depends(get_db_session)],
    user: Annotated[User, Depends(require_bearer_token)],
) -> VolunteerSchedule:
    service = _volunteer_schedule_service(db_session, service_id)
    today = date.today()
    service_date = service.starts_at.date()
    return SqlAlchemyVolunteerScheduleRepository(db_session).snapshot(
        service,
        can_edit_schedule(service_date, today, user.role, "planned"),
        can_edit_schedule(service_date, today, user.role, "actual"),
    )


@app.put("/api/services/{service_id}/volunteer-schedule/{kind}/{volunteer_id}")
def save_volunteer_schedule_endpoint(
    service_id: UUID,
    kind: ScheduleKind,
    volunteer_id: UUID,
    body: VolunteerScheduleBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    user: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, str]:
    with _pager_operation_lock:
        try:
            service = _volunteer_schedule_service(db_session, service_id)
            _require_schedule_edit(service, user, kind)
            SqlAlchemyVolunteerScheduleRepository(db_session).save(
                service_id, volunteer_id, body.role, body.session_id, kind, user.id
            )
            db_session.commit()
        except ScheduleNotFoundError as exc:
            db_session.rollback()
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ScheduleConflictError as exc:
            db_session.rollback()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except IntegrityError as exc:
            db_session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Volunteer assignment conflicts with existing data",
            ) from exc
        except Exception:
            db_session.rollback()
            raise
    return {"status": "saved"}


@app.delete(
    "/api/services/{service_id}/volunteer-schedule/{kind}/{volunteer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_volunteer_schedule_endpoint(
    service_id: UUID,
    kind: ScheduleKind,
    volunteer_id: UUID,
    db_session: Annotated[Session, Depends(get_db_session)],
    user: Annotated[User, Depends(require_bearer_token)],
) -> None:
    with _pager_operation_lock:
        try:
            service = _volunteer_schedule_service(db_session, service_id)
            _require_schedule_edit(service, user, kind)
            SqlAlchemyVolunteerScheduleRepository(db_session).remove(
                service_id, volunteer_id, kind
            )
            db_session.commit()
        except Exception:
            db_session.rollback()
            raise


@app.get("/api/services")
def list_services_endpoint(
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
    date_filter: Annotated[date | None, Query(alias="date")] = None,
) -> list[dict[str, str | None]]:
    if date_filter == date.today():
        with _recurring_service_generation_lock:
            try:
                generate_services_for_date(
                    session,
                    date_filter,
                )
                session.commit()
            except RoomAgeRangeNotConfiguredError as exc:
                session.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=str(exc),
                ) from exc
            except Exception:
                session.rollback()
                raise

    statement = select(ServiceModel).where(ServiceModel.is_cancelled.is_(False))

    if date_filter is not None:
        start = datetime.combine(date_filter, time.min)
        end = start + timedelta(days=1)

        statement = statement.where(
            ServiceModel.starts_at >= start,
            ServiceModel.starts_at < end,
        )

    statement = statement.order_by(
        ServiceModel.starts_at,
        ServiceModel.id,
    )

    services = session.scalars(statement).all()

    return [
        {
            "service_id": str(service.id),
            "name": service.name,
            "starts_at": service.starts_at.isoformat(),
            "ends_at": (
                service.ends_at.isoformat() if service.ends_at is not None else None
            ),
        }
        for service in services
    ]


@app.post(
    "/api/services",
    response_model=CreateServiceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_service_endpoint(
    body: CreateServiceBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> CreateServiceResponse:
    repository = SqlAlchemyCreateServiceRepository(session)

    try:
        result = create_service(
            CreateServiceRequest(
                name=body.name,
                starts_at=body.starts_at,
                ends_at=body.ends_at,
            ),
            repository,
        )

        session.commit()
    except RoomAgeRangeNotConfiguredError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except Exception:
        session.rollback()
        raise

    return CreateServiceResponse(
        service_id=result.service_id,
    )


@app.get("/api/services/{service_id}/attendances")
def get_service_attendances(
    service_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> list[dict[str, str | None]]:

    _ensure_service_available(session, service_id)
    service = session.get(ServiceModel, service_id)

    if service is None:
        raise HTTPException(
            status_code=404,
            detail="Service not found",
        )

    repository = SqlAlchemyServiceAttendanceRepository(session)

    attendances = list_service_attendances(
        service_id,
        repository,
    )

    return [
        {
            "attendance_id": str(item.attendance_id),
            "service_id": str(item.service_id),
            "child_id": str(item.child_id),
            "child_name": item.child_name,
            "room_id": str(item.room_id),
            "room_name": item.room_name,
            "pager_code": item.pager_code,
            "checked_in_at": item.checked_in_at.isoformat(),
            "checked_out_at": (
                item.checked_out_at.isoformat()
                if item.checked_out_at is not None
                else None
            ),
        }
        for item in attendances
    ]


@app.get(
    "/api/services/{service_id}/volunteers",
    response_model=list[ListVolunteerAssignmentResponse],
    status_code=status.HTTP_200_OK,
)
def list_service_volunteers_endpoint(
    service_id: UUID,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_bearer_token),
) -> list[ListVolunteerAssignmentResponse]:
    _ensure_service_available(db_session, service_id)
    repository = SqlAlchemyListVolunteerAssignmentsRepository(db_session)

    try:
        assignments = list_volunteer_assignments(
            service_id=service_id,
            repository=repository,
        )
    except ListVolunteerAssignmentsServiceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Service not found",
        ) from exc

    return [
        ListVolunteerAssignmentResponse(
            assignment_id=item.assignment_id,
            service_id=item.service_id,
            session_id=item.session_id,
            volunteer_id=item.volunteer_id,
            volunteer_name=item.volunteer_name,
            role=item.role,
        )
        for item in assignments
    ]


@app.post(
    "/api/admin/pagers",
    response_model=CreatePagerResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pager_endpoint(
    body: CreatePagerBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> CreatePagerResponse:
    repository = SqlAlchemyCreatePagerRepository(session)

    try:
        result = create_pager(
            CreatePagerRequest(code=body.code),
            repository,
        )

        session.commit()

    except PagerCodeAlreadyExistsError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pager code already exists",
        ) from None

    except IntegrityError as exc:
        session.rollback()

        if "UNIQUE constraint failed: pagers.code" in str(exc.orig):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Pager code already exists",
            ) from None

        raise

    except Exception:
        session.rollback()
        raise

    return CreatePagerResponse(pager_id=result.pager_id)


@app.patch(
    "/api/admin/pagers/{pager_id}",
    status_code=status.HTTP_200_OK,
)
def update_pager_status_endpoint(
    pager_id: UUID,
    body: UpdatePagerStatusBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, str]:
    repository = SqlAlchemyUpdatePagerStatusRepository(session)

    _pager_operation_lock.acquire()

    try:
        update_pager_status(
            UpdatePagerStatusRequest(
                pager_id=pager_id,
                is_active=body.is_active,
            ),
            repository,
        )

        session.commit()

    except PagerNotFoundError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pager not found",
        ) from None

    except PagerHasActiveAssignmentError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pager has an active assignment",
        ) from None

    except Exception:
        session.rollback()
        raise

    finally:
        _pager_operation_lock.release()

    return {"status": "updated"}


@app.get(
    "/api/services/{service_id}/pagers",
    response_model=list[ListPagerResponse],
    status_code=status.HTTP_200_OK,
)
def list_service_pagers_endpoint(
    service_id: UUID,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_bearer_token),
) -> list[ListPagerResponse]:
    _ensure_service_available(db_session, service_id)
    repository = SqlAlchemyListPagersRepository(db_session)

    try:
        pagers = list_pagers(
            repository,
            service_id=service_id,
        )
    except ListPagersServiceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Service not found",
        ) from exc

    return [
        ListPagerResponse(
            id=pager.id,
            code=pager.code,
            is_active=pager.is_active,
            is_available=pager.is_available,
            assigned_family_id=pager.assigned_family_id,
        )
        for pager in pagers
    ]


@app.get(
    "/api/admin/pagers",
    response_model=list[PagerInventoryResponse],
)
def list_pager_inventory_endpoint(
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> list[PagerInventoryResponse]:
    repository = SqlAlchemyListPagerInventoryRepository(session)

    pagers = list_pager_inventory(repository)

    return [
        PagerInventoryResponse(
            id=pager.id,
            code=pager.code,
            is_active=pager.is_active,
            has_active_assignment=pager.has_active_assignment,
        )
        for pager in pagers
    ]


@app.post(
    "/api/rooms",
    response_model=CreateRoomResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_room_endpoint(
    body: CreateRoomBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> CreateRoomResponse:
    repository = SqlAlchemyCreateRoomRepository(session)

    try:
        result = create_room(
            CreateRoomRequest(
                name=body.name,
                min_age_years=body.min_age_years,
                max_age_years=body.max_age_years,
            ),
            repository,
        )

        session.commit()

    except RoomNameAlreadyExistsError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Room name already exists",
        ) from None

    except Exception:
        session.rollback()
        raise

    return CreateRoomResponse(room_id=result.room_id)


@app.get(
    "/api/rooms",
    response_model=list[RoomResponse],
)
def list_rooms_endpoint(
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> list[RoomResponse]:
    repository = SqlAlchemyListRoomsRepository(session)

    result = list_rooms(repository)

    return [
        RoomResponse(
            id=room.id,
            name=room.name,
            min_age_years=room.min_age_years,
            max_age_years=room.max_age_years,
        )
        for room in result
    ]


@app.patch(
    "/api/rooms/{room_id}",
    status_code=status.HTTP_200_OK,
)
def update_room_endpoint(
    room_id: UUID,
    body: UpdateRoomBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, str]:
    repository = SqlAlchemyUpdateRoomRepository(session)
    updates = body.model_dump(exclude_unset=True)

    try:
        update_room(
            UpdateRoomRequest(
                room_id=room_id,
                **updates,
            ),
            repository,
        )

        session.commit()

    except UpdateRoomNotFoundError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Room not found",
        ) from exc

    except RoomNameAlreadyExistsError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Room name already exists",
        ) from exc

    except InvalidAgeRangeError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    except Exception:
        session.rollback()
        raise

    return {"status": "updated"}


@app.get("/api/sessions")
def list_sessions_endpoint(
    service_id: UUID,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> list[dict[str, str | int]]:
    _ensure_service_available(db_session, service_id)
    repository = SqlAlchemyCreateSessionRepository(db_session)

    if repository.get_service(service_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Service not found",
        )

    sessions = repository.get_sessions_for_service(service_id)

    return [
        {
            "session_id": str(item.id),
            "service_id": str(item.service_id),
            "room_id": str(item.room_id),
            "name": item.name,
            "min_age_years": item.min_age_years,
            "max_age_years": item.max_age_years,
            "status": item.status.value,
        }
        for item in sessions
    ]


@app.post(
    "/api/sessions/{session_id}/open",
    status_code=status.HTTP_200_OK,
)
def open_session_endpoint(
    session_id: UUID,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_bearer_token),
) -> dict[str, str]:
    repository = SqlAlchemyManageSessionRepository(db_session)

    _pager_operation_lock.acquire()

    try:
        _ensure_session_service_available(db_session, session_id)
        result = open_session(
            session_id=session_id,
            repository=repository,
        )

        db_session.commit()

    except ManageSessionNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        ) from exc

    except InvalidSessionStatusTransitionError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invalid session status transition",
        ) from exc

    except Exception:
        db_session.rollback()
        raise

    finally:
        _pager_operation_lock.release()

    return {
        "session_id": str(result.session_id),
        "status": result.status,
    }


@app.get("/api/sessions/{session_id}/closure-history")
def get_session_closure_history_endpoint(
    session_id: UUID,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> SessionClosureHistory:
    repository = SqlAlchemySessionClosureHistoryRepository(db_session)
    with _pager_operation_lock:
        context = repository.context(session_id)
        if context is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return SessionClosureHistory(
            session_id=session_id,
            status=context.status,
            can_reopen=context.can_reopen(date.today()),
            events=repository.list_events(session_id),
        )


@app.post("/api/sessions/{session_id}/reopen")
def reopen_session_endpoint(
    session_id: UUID,
    body: ReopenSessionBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    user: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, str]:
    repository = SqlAlchemySessionClosureHistoryRepository(db_session)
    with _pager_operation_lock:
        try:
            context = repository.context(session_id)
            if context is None:
                raise HTTPException(status_code=404, detail="Session not found")
            if context.service_is_cancelled:
                raise HTTPException(status_code=409, detail="Service is cancelled")
            today = date.today()
            if context.service_date != today:
                raise HTTPException(
                    status_code=409,
                    detail="Only today's sessions can be reopened",
                )
            if not context.can_reopen(today):
                raise HTTPException(
                    status_code=409, detail="Invalid session status transition"
                )
            result = reopen_session(
                session_id, SqlAlchemyManageSessionRepository(db_session)
            )
            repository.record(session_id, "reopened", user, reason=body.reason)
            db_session.commit()
        except ManageSessionNotFoundError as exc:
            db_session.rollback()
            raise HTTPException(status_code=404, detail="Session not found") from exc
        except InvalidSessionStatusTransitionError as exc:
            db_session.rollback()
            raise HTTPException(
                status_code=409, detail="Invalid session status transition"
            ) from exc
        except Exception:
            db_session.rollback()
            raise

    return {"session_id": str(result.session_id), "status": result.status}


@app.post(
    "/api/sessions/{session_id}/close",
    status_code=status.HTTP_200_OK,
)
def close_session_endpoint(
    session_id: UUID,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_bearer_token),
) -> dict[str, str]:
    repository = SqlAlchemyManageSessionRepository(db_session)

    _pager_operation_lock.acquire()

    try:
        result = close_session(
            session_id=session_id,
            repository=repository,
        )
        SqlAlchemySessionClosureHistoryRepository(db_session).record(
            session_id, "closed", _auth
        )

        db_session.commit()

    except ManageSessionNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        ) from exc

    except SessionHasActiveAttendancesError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Session has active attendances",
        ) from exc

    except InvalidSessionStatusTransitionError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invalid session status transition",
        ) from exc

    except Exception:
        db_session.rollback()
        raise

    finally:
        _pager_operation_lock.release()

    return {
        "session_id": str(result.session_id),
        "status": result.status,
    }


@app.post(
    "/api/sessions",
    response_model=CreateSessionResponse,
    status_code=201,
)
def create_session_endpoint(
    body: CreateSessionBody,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_admin),
) -> CreateSessionResponse:
    repository = SqlAlchemyCreateSessionRepository(db_session)

    _pager_operation_lock.acquire()

    try:
        _ensure_service_available(db_session, body.service_id)
        result = create_session(
            CreateSessionRequest(
                service_id=body.service_id,
                room_id=body.room_id,
                name=body.name,
                min_age_years=body.min_age_years,
                max_age_years=body.max_age_years,
            ),
            repository,
        )

        db_session.commit()

    except ServiceNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=404,
            detail="Service not found",
        ) from exc

    except RoomNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=404,
            detail="Room not found",
        ) from exc
    except RoomInactiveError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Room is inactive",
        ) from exc
    except RoomAlreadyAssignedInServiceError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Room already assigned to this service",
        ) from exc
    except InvalidAgeRangeError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=422,
            detail="Invalid age range",
        ) from exc

    except Exception:
        db_session.rollback()
        raise

    finally:
        _pager_operation_lock.release()

    return CreateSessionResponse(session_id=result.session_id)


@app.post(
    "/api/sessions/{session_id}/volunteers",
    response_model=AssignVolunteerResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_volunteer_endpoint(
    session_id: UUID,
    body: AssignVolunteerBody,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_bearer_token),
) -> AssignVolunteerResponse:
    repository = SqlAlchemyAssignVolunteerRepository(db_session)

    _pager_operation_lock.acquire()

    try:
        _ensure_session_service_available(db_session, session_id)
        session_model = db_session.get(SessionModel, session_id)
        if session_model is not None:
            service = _volunteer_schedule_service(db_session, session_model.service_id)
            _require_schedule_edit(service, _auth, "planned")
        result = assign_volunteer(
            AssignVolunteerRequest(
                session_id=session_id,
                volunteer_id=body.volunteer_id,
                role=body.role,
            ),
            repository,
        )
        db_session.commit()

    except AssignVolunteerSessionNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        ) from exc

    except AssignVolunteerNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Volunteer not found",
        ) from exc

    except VolunteerInactiveError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Volunteer is inactive",
        ) from exc

    except VolunteerAlreadyAssignedInServiceError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Volunteer already assigned to this service",
        ) from exc

    except IntegrityError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Volunteer assignment conflicts with existing data",
        ) from exc

    except Exception:
        db_session.rollback()
        raise

    finally:
        _pager_operation_lock.release()

    return AssignVolunteerResponse(
        assignment_id=result.assignment_id,
    )


@app.delete(
    "/api/volunteer-assignments/{assignment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_volunteer_assignment_endpoint(
    assignment_id: UUID,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_bearer_token),
) -> None:
    repository = SqlAlchemyRemoveVolunteerAssignmentRepository(db_session)

    with _pager_operation_lock:
        try:
            assignment = repository.get_by_id(assignment_id)
            if assignment is not None:
                service = _volunteer_schedule_service(db_session, assignment.service_id)
                _require_schedule_edit(service, _auth, "planned")
            remove_volunteer_assignment(
                assignment_id=assignment_id,
                repository=repository,
            )
            db_session.commit()

        except VolunteerAssignmentNotFoundError as exc:
            db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Volunteer assignment not found",
            ) from exc

        except Exception:
            db_session.rollback()
            raise


_pager_operation_lock = Lock()


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


@app.get("/api/services/{service_id}/pending-attendances")
def get_pending_attendances_endpoint(
    service_id: UUID,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> PendingAttendanceReport:
    _ensure_service_available(db_session, service_id)
    repository = SqlAlchemyAttendanceRegularizationRepository(db_session)
    try:
        return get_pending_attendances(repository, service_id, datetime.now())
    except ReceptionServiceNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Service not found") from exc


@app.post("/api/services/{service_id}/regularize-attendances")
def regularize_attendances_endpoint(
    service_id: UUID,
    body: RegularizeAttendancesBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, list[UUID]]:
    if not body.confirmed or len(set(body.attendance_ids)) != len(body.attendance_ids):
        raise HTTPException(
            status_code=422,
            detail="Explicit confirmation and unique attendance IDs required",
        )

    repository = SqlAlchemyAttendanceRegularizationRepository(db_session)
    with _pager_operation_lock:
        try:
            _ensure_service_available(db_session, service_id)
            regularize_pending_attendances(
                repository,
                service_id=service_id,
                attendance_ids=body.attendance_ids,
                user_id=_auth.id,
                now=datetime.now(),
                occurred_at=datetime.now(UTC).replace(tzinfo=None),
            )
            db_session.commit()
        except ReceptionServiceNotFoundError as exc:
            db_session.rollback()
            raise HTTPException(status_code=404, detail="Service not found") from exc
        except RegularizationConflictError as exc:
            db_session.rollback()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception:
            db_session.rollback()
            raise

    return {"regularized_attendance_ids": body.attendance_ids}


@app.post("/api/services/{service_id}/pending-pagers/{assignment_id}/confirm-return")
def confirm_previous_pager_return_endpoint(
    service_id: UUID,
    assignment_id: UUID,
    body: ConfirmPagerReturnBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, UUID]:
    if not body.confirmed:
        raise HTTPException(status_code=422, detail="Explicit confirmation required")

    repository = SqlAlchemyAttendanceRegularizationRepository(db_session)
    with _pager_operation_lock:
        try:
            _ensure_service_available(db_session, service_id)
            confirm_previous_pager_return(
                repository,
                service_id=service_id,
                assignment_id=assignment_id,
                now=datetime.now(),
                occurred_at=datetime.now(UTC).replace(tzinfo=None),
            )
            db_session.commit()
        except ReceptionServiceNotFoundError as exc:
            db_session.rollback()
            raise HTTPException(status_code=404, detail="Service not found") from exc
        except RegularizationConflictError as exc:
            db_session.rollback()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception:
            db_session.rollback()
            raise

    return {"assignment_id": assignment_id}


@app.post(
    "/api/check-ins",
    response_model=CheckInResponse,
    status_code=status.HTTP_201_CREATED,
)
def check_in_child_endpoint(
    body: CheckInBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> CheckInResponse:
    repository = SqlAlchemyCheckInRepository(db_session)

    _pager_operation_lock.acquire()

    try:
        _ensure_session_service_available(db_session, body.session_id)
        result = check_in_with_room_redirect(
            CheckInRequest(
                child_id=body.child_id,
                session_id=body.session_id,
                occurred_at=_naive_utc(body.occurred_at),
                pager_id=body.pager_id,
            ),
            repository,
            suggest_room_redirect=body.suggest_room_redirect,
            redirect_session_id=body.redirect_session_id,
        )

        db_session.commit()

    except (ChildNotFoundError, SessionNotFoundError) as exc:
        db_session.rollback()

        detail = (
            "Child not found"
            if isinstance(exc, ChildNotFoundError)
            else "Session not found"
        )

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
        ) from exc

    except (
        ChildAlreadyCheckedInError,
        SessionNotOpenError,
        ChildInactiveError,
        FamilyInactiveError,
    ) as exc:
        db_session.rollback()

        details = {
            ChildAlreadyCheckedInError: "Child already checked in",
            SessionNotOpenError: "Session is not open",
            ChildInactiveError: "Child is inactive",
            FamilyInactiveError: "Family is inactive",
        }

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=details[type(exc)],
        ) from exc

    except PendingAttendanceError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "pending_attendance",
                "attendance_ids": [str(item) for item in exc.attendance_ids],
            },
        ) from exc

    except PagerRequiredError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pager is required",
        ) from exc

    except CheckInPagerNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pager not found",
        ) from exc

    except (PagerAlreadyAssignedError, PagerInactiveError) as exc:
        db_session.rollback()

        detail = (
            "Pager is inactive"
            if isinstance(exc, PagerInactiveError)
            else "Pager already assigned"
        )

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
        ) from exc

    except RoomRedirectRequiredError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "room_redirect_required",
                "age": exc.options.age,
                "destinations": [
                    {
                        "session_id": str(item.session_id),
                        "name": item.name,
                        "min_age_years": item.min_age_years,
                        "max_age_years": item.max_age_years,
                        "status": item.status,
                    }
                    for item in exc.options.destinations
                ],
            },
        ) from exc

    except RoomRedirectConflictError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except ChildAgeOutOfRangeError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Child age is out of range",
        ) from exc

    except Exception:
        db_session.rollback()
        raise

    finally:
        _pager_operation_lock.release()

    return CheckInResponse(attendance_id=result.attendance_id)


@app.post(
    "/api/check-outs",
    response_model=CheckOutResponse,
    status_code=status.HTTP_200_OK,
)
def check_out_child_endpoint(
    body: CheckOutBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> CheckOutResponse:
    repository = SqlAlchemyCheckOutRepository(db_session)

    _pager_operation_lock.acquire()

    try:
        result = check_out_child(
            CheckOutRequest(
                attendance_id=body.attendance_id,
                guardian_id=body.guardian_id,
                occurred_at=_naive_utc(body.occurred_at),
            ),
            repository,
        )

        db_session.commit()

    except AttendanceNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attendance not found",
        ) from exc

    except AttendanceAlreadyCheckedOutError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Attendance already checked out",
        ) from exc

    except CheckOutBeforeCheckInError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Check-out cannot occur before check-in",
        ) from exc

    except CheckOutBeforePagerAssignmentError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Check-out cannot occur before pager assignment",
        ) from exc

    except GuardianNotAuthorizedForPickupError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Guardian is not authorized to pick up this child",
        ) from exc

    except Exception:
        db_session.rollback()
        raise

    finally:
        _pager_operation_lock.release()

    return CheckOutResponse(attendance_id=result.attendance_id)


def _serialize_recurring_service_schedule(
    schedule: RecurringServiceScheduleModel,
) -> dict[str, object]:
    return {
        "id": schedule.id,
        "name": schedule.name,
        "frequency": schedule.frequency,
        "start_date": (
            schedule.start_date.isoformat() if schedule.start_date is not None else None
        ),
        "weekday": schedule.weekday,
        "day_of_month": schedule.day_of_month,
        "starts_at": schedule.starts_at.isoformat(),
        "ends_at": schedule.ends_at.isoformat(),
        "is_active": schedule.is_active,
    }


@app.get("/api/admin/recurring-services")
def list_recurring_services_endpoint(
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> list[dict[str, object]]:
    schedules = db_session.scalars(
        select(RecurringServiceScheduleModel).order_by(
            RecurringServiceScheduleModel.frequency,
            RecurringServiceScheduleModel.weekday,
            RecurringServiceScheduleModel.day_of_month,
            RecurringServiceScheduleModel.starts_at,
            RecurringServiceScheduleModel.id,
        )
    ).all()

    return [_serialize_recurring_service_schedule(schedule) for schedule in schedules]


@app.get("/api/settings")
def get_reception_settings_endpoint(
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, bool]:
    settings = SqlAlchemyMinistrySettingsRepository(db_session).get()
    return {
        "pager_required": settings.pager_required if settings is not None else False
    }


@app.get("/api/admin/settings")
def get_ministry_settings_endpoint(
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, bool]:
    repository = SqlAlchemyMinistrySettingsRepository(db_session)
    settings = repository.get()

    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ministry settings not found",
        )

    return {"pager_required": settings.pager_required}


@app.patch("/api/admin/settings")
def update_ministry_settings_endpoint(
    body: UpdateMinistrySettingsBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, bool]:
    repository = SqlAlchemyMinistrySettingsRepository(db_session)
    settings = repository.get()

    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ministry settings not found",
        )

    try:
        settings.pager_required = body.pager_required
        repository.save(settings)
        db_session.commit()
    except Exception:
        db_session.rollback()
        raise

    return {"pager_required": settings.pager_required}


@app.post(
    "/api/admin/recurring-services",
    status_code=status.HTTP_201_CREATED,
)
def create_recurring_service_schedule_endpoint(
    body: CreateRecurringServiceScheduleBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, object]:
    schedule = RecurringServiceScheduleModel(
        name=body.name,
        frequency=body.frequency,
        start_date=body.start_date,
        weekday=body.weekday,
        day_of_month=(
            body.start_date.day
            if body.frequency == "monthly" and body.start_date is not None
            else None
        ),
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        is_active=True,
    )

    try:
        db_session.add(schedule)
        db_session.commit()
        db_session.refresh(schedule)
    except Exception:
        db_session.rollback()
        raise

    return _serialize_recurring_service_schedule(schedule)


@app.patch("/api/admin/recurring-services/{schedule_id}")
def update_recurring_service_schedule_endpoint(
    schedule_id: int,
    body: UpdateRecurringServiceScheduleBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_admin)],
) -> dict[str, object]:
    with _recurring_service_generation_lock, _pager_operation_lock:
        schedule = db_session.get(RecurringServiceScheduleModel, schedule_id)

        if schedule is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Recurring service schedule not found",
            )

        updates = body.model_dump(exclude_unset=True)

        for field in ("frequency", "starts_at", "ends_at", "is_active"):
            if field in updates and updates[field] is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"{field} cannot be null",
                )

        frequency = updates.get("frequency", schedule.frequency)
        start_date = updates.get("start_date", schedule.start_date)
        weekday = updates.get("weekday", schedule.weekday)

        if "weekday" not in updates:
            if frequency != "weekly":
                weekday = None
            elif start_date is not None:
                weekday = start_date.weekday()

        try:
            validated = CreateRecurringServiceScheduleBody.model_validate(
                {
                    "name": updates.get("name", schedule.name),
                    "frequency": frequency,
                    "start_date": start_date,
                    "weekday": weekday,
                    "starts_at": updates.get("starts_at", schedule.starts_at),
                    "ends_at": updates.get("ends_at", schedule.ends_at),
                }
            )
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=exc.errors(
                    include_context=False,
                    include_input=False,
                    include_url=False,
                ),
            ) from exc

        try:
            schedule.name = validated.name
            schedule.frequency = validated.frequency
            schedule.start_date = validated.start_date
            schedule.weekday = validated.weekday
            schedule.day_of_month = (
                validated.start_date.day
                if validated.frequency == "monthly" and validated.start_date is not None
                else None
            )
            schedule.starts_at = validated.starts_at
            schedule.ends_at = validated.ends_at
            schedule.is_active = updates.get("is_active", schedule.is_active)

            if "is_active" in updates:
                update_occurrence_availability(
                    db_session, schedule.id, schedule.is_active, date.today()
                )

            db_session.commit()
            db_session.refresh(schedule)
        except Exception:
            db_session.rollback()
            raise

        return _serialize_recurring_service_schedule(schedule)


@app.post("/api/auth/login", response_model=LoginResponse)
def login_endpoint(
    body: LoginBody,
    db_session: Annotated[Session, Depends(get_db_session)],
    token_service: Annotated[
        JwtTokenService,
        Depends(get_jwt_token_service),
    ],
) -> LoginResponse:
    repository = SqlAlchemyUserRepository(db_session)

    user = authenticate_user(
        username=body.username,
        password=body.password,
        repository=repository,
        password_hasher=PasswordHasher(),
    )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return LoginResponse(
        access_token=token_service.create_access_token(user.id),
        role=user.role,
    )


@app.patch(
    "/api/children/{child_id}",
    status_code=status.HTTP_200_OK,
)
def update_child_endpoint(
    child_id: UUID,
    body: UpdateChildBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, str]:
    repository = SqlAlchemyUpdateChildRepository(session)
    updates = body.model_dump(exclude_unset=True, exclude={"photo"})

    try:
        photo = _prepare_child_photo(body.photo)
        if updates:
            update_child(
                UpdateChildRequest(child_id=child_id, **updates),
                repository,
            )
        elif session.get(ChildModel, child_id) is None:
            raise UpdateChildNotFoundError()

        if "photo" in body.model_fields_set:
            photo_repository = SqlAlchemyChildPhotoRepository(session)
            if photo is None:
                photo_repository.remove(child_id)
            else:
                photo_repository.replace(child_id, photo, _auth.id)
        session.commit()

    except InvalidChildPhotoError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except UpdateChildNotFoundError as exc:
        session.rollback()
        raise HTTPException(
            status_code=404,
            detail="Child not found",
        ) from exc

    except Exception:
        session.rollback()
        raise

    return {"status": "updated"}


@app.patch("/api/guardians/{guardian_id}", status_code=status.HTTP_200_OK)
def update_guardian_endpoint(
    guardian_id: UUID,
    body: UpdateGuardianBody,
    session: Annotated[Session, Depends(get_db_session)],
    _auth: Annotated[User, Depends(require_bearer_token)],
) -> dict[str, str]:
    repository = SqlAlchemyUpdateGuardianRepository(session)
    updates = body.model_dump(exclude_unset=True)

    try:
        update_guardian(
            UpdateGuardianRequest(guardian_id=guardian_id, **updates),
            repository,
        )
        session.commit()
    except UpdateGuardianNotFoundError as exc:
        session.rollback()
        raise HTTPException(
            status_code=404,
            detail="Guardian not found",
        ) from exc
    except Exception:
        session.rollback()
        raise

    return {"status": "updated"}


@app.post(
    "/api/volunteers",
    response_model=CreateVolunteerResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_volunteer_endpoint(
    body: CreateVolunteerBody,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_admin),
) -> CreateVolunteerResponse:
    repository = SqlAlchemyVolunteerRepository(db_session)

    try:
        volunteer_id = create_volunteer(
            CreateVolunteerRequest(full_name=body.full_name),
            repository,
        )

        db_session.commit()

    except ValueError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    return CreateVolunteerResponse(
        id=volunteer_id,
        full_name=body.full_name.strip(),
        is_active=True,
    )


@app.get(
    "/api/volunteers",
    response_model=list[ListVolunteerResponse],
    status_code=status.HTTP_200_OK,
)
def list_volunteers_endpoint(
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_bearer_token),
) -> list[ListVolunteerResponse]:
    repository = SqlAlchemyVolunteerRepository(db_session)

    volunteers = list_volunteers(repository=repository)

    return [
        ListVolunteerResponse(
            id=volunteer.id,
            full_name=volunteer.full_name,
            is_active=volunteer.is_active,
        )
        for volunteer in volunteers
    ]


@app.patch(
    "/api/volunteers/{volunteer_id}",
    status_code=status.HTTP_200_OK,
)
def update_volunteer_endpoint(
    volunteer_id: UUID,
    body: UpdateVolunteerBody,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_admin),
) -> dict[str, str]:
    repository = SqlAlchemyVolunteerRepository(db_session)
    updates = body.model_dump(exclude_unset=True)

    try:
        update_volunteer(
            UpdateVolunteerRequest(
                volunteer_id=volunteer_id,
                **updates,
            ),
            repository,
        )

        db_session.commit()

    except UpdateVolunteerNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Volunteer not found",
        ) from exc

    except Exception:
        db_session.rollback()
        raise

    return {"status": "updated"}


@app.patch(
    "/api/volunteers/{volunteer_id}/status",
    response_model=ListVolunteerResponse,
    status_code=status.HTTP_200_OK,
)
def update_volunteer_status_endpoint(
    volunteer_id: UUID,
    body: UpdateVolunteerStatusBody,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_admin),
) -> ListVolunteerResponse:
    repository = SqlAlchemyVolunteerRepository(db_session)

    try:
        volunteer = update_volunteer_status(volunteer_id, body.is_active, repository)
        db_session.commit()
    except UpdateVolunteerNotFoundError as exc:
        db_session.rollback()
        raise HTTPException(status_code=404, detail="Volunteer not found") from exc
    except Exception:
        db_session.rollback()
        raise

    return ListVolunteerResponse(
        id=volunteer.id,
        full_name=volunteer.full_name,
        is_active=volunteer.is_active,
    )


@app.get(
    "/api/users",
    response_model=list[ListUserResponse],
    status_code=status.HTTP_200_OK,
)
def list_users_endpoint(
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_admin),
) -> list[ListUserResponse]:
    repository = SqlAlchemyUserRepository(db_session)

    users = list_users(repository=repository)

    return [
        ListUserResponse(
            id=user.id,
            username=user.username,
            role=user.role,
            is_active=user.is_active,
        )
        for user in users
    ]


@contextmanager
def _user_management_transaction(
    session: Session,
    authenticated_user: User,
    *,
    admin_only: bool = True,
) -> Iterator[SqlAlchemyUserRepository]:
    # The desktop deployment runs one backend process. Serialize account
    # writes so checking the last administrator and committing are atomic
    # relative to the other account-management requests.
    with _user_management_lock:
        # Authentication has only performed reads. Finish that transaction
        # before rechecking permissions under the lock.
        session.rollback()
        repository = SqlAlchemyUserRepository(session)
        try:
            actor = repository.get_by_id(authenticated_user.id)
            if actor is None or not actor.is_active:
                raise HTTPException(
                    status_code=401, detail="User not found or inactive"
                )
            if admin_only and actor.role != "admin":
                raise HTTPException(status_code=403, detail="Admin access required")

            yield repository
            session.commit()
        except (UserNotFoundError, ChangePasswordUserNotFoundError) as exc:
            session.rollback()
            code = 404 if admin_only else 401
            detail = "User not found" if admin_only else "User not found or inactive"
            raise HTTPException(status_code=code, detail=detail) from exc
        except InvalidCurrentPasswordError as exc:
            session.rollback()
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (UsernameAlreadyExistsError, UserManagementConflictError) as exc:
            session.rollback()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            session.rollback()
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except IntegrityError as exc:
            session.rollback()
            message = str(exc.orig).lower()
            if "unique constraint failed" in message and (
                "users.username" in message or "uq_users_username_lower" in message
            ):
                raise HTTPException(
                    status_code=409, detail="Username already exists"
                ) from exc
            raise
        except Exception:
            session.rollback()
            raise


@app.post(
    "/api/users",
    response_model=CreateUserResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_user_endpoint(
    body: CreateUserBody,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_admin),
) -> CreateUserResponse:
    with _user_management_transaction(db_session, _auth) as repository:
        user_id = create_user(
            CreateUserRequest(
                username=body.username,
                password=body.password,
                role=body.role,
            ),
            repository,
            PasswordHasher(),
        )

    return CreateUserResponse(
        id=user_id,
        username=body.username.strip(),
        role=body.role,
        is_active=True,
    )


@app.patch(
    "/api/users/{user_id}/status",
    response_model=UpdateUserStatusResponse,
    status_code=status.HTTP_200_OK,
)
def update_user_status_endpoint(
    user_id: UUID,
    body: UpdateUserStatusBody,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_admin),
) -> UpdateUserStatusResponse:
    with _user_management_transaction(db_session, _auth) as repository:
        authorize_user_status_change(
            repository,
            actor_id=_auth.id,
            user_id=user_id,
            is_active=body.is_active,
        )
        updated_user = update_user_status(
            user_id=user_id,
            is_active=body.is_active,
            repository=repository,
        )

    return UpdateUserStatusResponse(
        id=updated_user.id,
        username=updated_user.username,
        role=updated_user.role,
        is_active=updated_user.is_active,
    )


@app.patch("/api/users/{user_id}", response_model=ListUserResponse)
def update_user_profile_endpoint(
    user_id: UUID,
    body: UpdateUserProfileBody,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_admin),
) -> ListUserResponse:
    with _user_management_transaction(db_session, _auth) as repository:
        updated = update_user_profile(
            repository,
            actor_id=_auth.id,
            user_id=user_id,
            username=body.username,
            role=body.role,
        )

    return ListUserResponse(
        id=updated.id,
        username=updated.username,
        role=updated.role,
        is_active=updated.is_active,
    )


@app.patch(
    "/api/users/me/password",
    status_code=status.HTTP_204_NO_CONTENT,
)
def change_own_password_endpoint(
    body: ChangePasswordBody,
    db_session: Session = Depends(get_db_session),
    authenticated_user: User = Depends(require_bearer_token),
) -> None:
    with _user_management_transaction(
        db_session, authenticated_user, admin_only=False
    ) as repository:
        change_password(
            user_id=authenticated_user.id,
            current_password=body.current_password,
            new_password=body.new_password,
            repository=repository,
            password_hasher=PasswordHasher(),
        )


@app.patch(
    "/api/users/{user_id}/password",
    status_code=status.HTTP_204_NO_CONTENT,
)
def reset_user_password_endpoint(
    user_id: UUID,
    body: ResetUserPasswordBody,
    db_session: Session = Depends(get_db_session),
    _auth: User = Depends(require_admin),
) -> None:
    with _user_management_transaction(db_session, _auth) as repository:
        reset_user_password(
            repository,
            PasswordHasher(),
            actor_id=_auth.id,
            user_id=user_id,
            new_password=body.new_password,
        )
