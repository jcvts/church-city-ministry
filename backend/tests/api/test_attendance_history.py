from datetime import date, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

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
from tests.api.test_main import (
    api_client as api_client,
)
from tests.api.test_main import (
    create_authenticated_headers,
    create_check_in_scenario,
)


def test_attendance_history_permissions_and_validation(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    volunteer = create_authenticated_headers(db)
    admin = create_authenticated_headers(db, role="admin")
    child_id, _ = create_check_in_scenario(db)
    individual = f"/api/children/{child_id}/attendance-history"
    consolidated = "/api/admin/attendance-history"
    options = f"{consolidated}/options"
    children = "/api/attendance-history/children"

    assert client.get(individual).status_code == 401
    assert client.get(children, params={"name": "Maria"}).status_code == 401
    assert client.get(consolidated).status_code == 401
    assert client.get(consolidated, headers=volunteer).status_code == 403
    assert client.get(options, headers=volunteer).status_code == 403
    assert client.get(individual, headers=volunteer).json() == {
        "items": [],
        "total": 0,
        "limit": 100,
        "offset": 0,
    }
    assert (
        client.get(
            f"/api/children/{uuid4()}/attendance-history", headers=volunteer
        ).status_code
        == 404
    )
    assert (
        client.get(consolidated, headers=admin, params={"limit": 201}).status_code
        == 422
    )
    assert (
        client.get(consolidated, headers=admin, params={"offset": -1}).status_code
        == 422
    )
    assert (
        client.get(
            consolidated,
            headers=admin,
            params={"start_date": "2026-11-02", "end_date": "2026-11-01"},
        ).status_code
        == 422
    )
    assert (
        client.get(children, headers=volunteer, params={"name": "  "}).status_code
        == 422
    )
    assert client.get(options, headers=admin).json() == {"services": [], "rooms": []}


def test_attendance_history_temporal_pagers_and_filters(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    volunteer = create_authenticated_headers(db)
    admin = create_authenticated_headers(db, role="admin")
    child_id, session_id = create_check_in_scenario(db, child_is_active=False)
    child = db.get(ChildModel, child_id)
    session = db.get(SessionModel, session_id)
    assert child is not None and session is not None
    service = db.get(ServiceModel, session.service_id)
    room = db.get(RoomModel, session.room_id)
    assert service is not None and room is not None
    service.starts_at = datetime(2020, 1, 2, 9)
    service.ends_at = datetime(2020, 1, 2, 12)
    service.is_cancelled = True
    room.is_active = False

    guardian_id, sibling_id, old_pager_id, new_pager_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    admin_id = db.scalar(select(UserModel.id).where(UserModel.role == "admin"))
    assert admin_id is not None
    db.add_all(
        [
            GuardianModel(
                id=guardian_id,
                family_id=child.family_id,
                full_name="Responsável teste",
                is_active=False,
                phone=None,
            ),
            ChildModel(
                id=sibling_id,
                family_id=child.family_id,
                full_name="Irmão teste",
                birth_date=date(2019, 1, 1),
                is_active=True,
            ),
            PagerModel(id=old_pager_id, code="H-01", is_active=False),
            PagerModel(id=new_pager_id, code="H-02", is_active=True),
        ]
    )
    db.flush()
    start = datetime(2020, 1, 2, 12)
    first_id, second_id, sibling_attendance_id, pending_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    hour = timedelta(hours=1)
    db.add_all(
        [
            AttendanceModel(
                id=first_id,
                child_id=child_id,
                session_id=session_id,
                checked_in_at=start,
                checked_out_at=start + hour,
                checked_out_by_guardian_id=guardian_id,
            ),
            AttendanceModel(
                id=second_id,
                child_id=child_id,
                session_id=session_id,
                checked_in_at=start + hour,
                regularized_at=start + 2 * hour,
                regularized_by_user_id=admin_id,
            ),
            AttendanceModel(
                id=sibling_attendance_id,
                child_id=sibling_id,
                session_id=session_id,
                checked_in_at=start + timedelta(minutes=15),
                checked_out_at=start + timedelta(minutes=45),
                checked_out_by_guardian_id=guardian_id,
            ),
            AttendanceModel(
                id=pending_id,
                child_id=sibling_id,
                session_id=session_id,
                checked_in_at=start + 3 * hour,
            ),
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=old_pager_id,
                family_id=child.family_id,
                service_id=service.id,
                assigned_at=start,
                released_at=start + hour,
            ),
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=new_pager_id,
                family_id=child.family_id,
                service_id=service.id,
                assigned_at=start + hour,
                released_at=start + 2 * hour,
            ),
        ]
    )
    db.commit()

    individual = f"/api/children/{child_id}/attendance-history"
    consolidated = "/api/admin/attendance-history"
    response = client.get(individual, headers=volunteer)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["total"] == 2
    second, first = result["items"]
    assert first["attendance_id"] == str(first_id)
    assert first["pager_codes"] == ["H-01"]
    assert first["status"] == "checked_out"
    assert first["checked_out_by_guardian_id"] == str(guardian_id)
    assert first["checked_out_by_guardian_name"] == "Responsável teste"
    assert first["child_is_active"] is False
    assert first["room_is_active"] is False
    assert first["service_is_cancelled"] is True
    assert second["attendance_id"] == str(second_id)
    assert second["pager_codes"] == ["H-02"]
    assert second["status"] == "regularized"
    assert second["checked_out_at"] is None
    assert second["checked_out_by_guardian_name"] is None
    assert second["regularized_at"] is not None
    assert second["regularized_by_user_id"] == str(admin_id)
    assert second["regularized_by_username"] is not None

    response = client.get(consolidated, headers=admin)
    assert response.status_code == 200, response.text
    all_items = response.json()
    assert all_items["total"] == 4
    by_id = {item["attendance_id"]: item for item in all_items["items"]}
    assert by_id[str(sibling_attendance_id)]["pager_codes"] == ["H-01"]
    assert by_id[str(pending_id)]["status"] == "pending"
    assert by_id[str(pending_id)]["pager_codes"] == []

    params = {
        "start_date": "2020-01-02",
        "end_date": "2020-01-02",
        "service_id": str(service.id),
        "room_id": str(room.id),
        "child_id": str(child_id),
        "limit": 1,
        "offset": 1,
    }
    response = client.get(consolidated, headers=admin, params=params)
    assert response.status_code == 200, response.text
    page = response.json()
    assert page["total"] == 2
    assert page["limit"] == 1 and page["offset"] == 1
    assert [item["attendance_id"] for item in page["items"]] == [str(first_id)]
    for key, value in [
        ("start_date", "2020-01-03"),
        ("service_id", str(uuid4())),
        ("room_id", str(uuid4())),
        ("child_id", str(uuid4())),
    ]:
        filtered = {**params, key: value, "offset": 0}
        if key == "start_date":
            filtered["end_date"] = value
        response = client.get(consolidated, headers=admin, params=filtered)
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 0

    response = client.get(
        "/api/attendance-history/children",
        headers=volunteer,
        params={"name": "maria"},
    )
    assert response.status_code == 200, response.text
    assert response.json()[0]["id"] == str(child_id)
    assert response.json()[0]["is_active"] is False
    response = client.get(f"{consolidated}/options", headers=admin)
    assert response.status_code == 200, response.text
    assert response.json()["services"][0]["id"] == str(service.id)
    assert response.json()["services"][0]["is_cancelled"] is True
    assert response.json()["rooms"][0]["is_active"] is False

    # Reading history must not change checkout, correction or assignment state.
    db.expire_all()
    pending = db.get(AttendanceModel, pending_id)
    assert pending is not None
    assert pending.checked_out_at is None and pending.regularized_at is None
    assert len(db.scalars(select(PagerAssignmentModel)).all()) == 2
