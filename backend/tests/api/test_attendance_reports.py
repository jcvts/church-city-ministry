import csv
from datetime import date, datetime, timedelta
from io import BytesIO, StringIO
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from church_city_kids.infrastructure.persistence.models import (
    AttendanceModel,
    ChildModel,
    PagerAssignmentModel,
    PagerModel,
    ServiceModel,
    SessionModel,
    UserModel,
)
from tests.api.test_main import api_client as api_client
from tests.api.test_main import create_authenticated_headers, create_check_in_scenario


def test_report_permissions_and_query_validation(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    volunteer = create_authenticated_headers(db)
    base = "/api/admin/attendance-history"
    for endpoint in (f"{base}/statistics", f"{base}/export"):
        assert client.get(endpoint).status_code == 401
        assert client.get(endpoint, headers=volunteer).status_code == 403
        response = client.get(
            endpoint,
            headers=admin,
            params={"start_date": "2026-12-20", "end_date": "2026-12-19"},
        )
        assert response.status_code == 422
    assert (
        client.get(
            f"{base}/export", headers=admin, params={"format": "pdf"}
        ).status_code
        == 422
    )
    stats = client.get(f"{base}/statistics", headers=admin)
    assert stats.status_code == 200, stats.text
    assert stats.json()["total_attendances"] == 0
    assert stats.json()["by_age"] == []
    export = client.get(f"{base}/export", headers=admin)
    assert export.status_code == 200
    assert len(export.content.decode("utf-8-sig").splitlines()) == 1


def test_report_uses_all_matching_history_records_and_ignores_pagination(
    api_client: tuple[TestClient, Session],
) -> None:
    client, db = api_client
    admin = create_authenticated_headers(db, role="admin")
    child_id, session_id = create_check_in_scenario(
        db, child_is_active=False, child_birth_date=date(2015, 10, 17)
    )
    child = db.get(ChildModel, child_id)
    session = db.get(SessionModel, session_id)
    admin_id = db.scalar(select(UserModel.id).where(UserModel.role == "admin"))
    assert child is not None and session is not None and admin_id is not None
    service = db.get(ServiceModel, session.service_id)
    assert service is not None
    service.starts_at = datetime(2020, 10, 17, 9)
    service.ends_at = datetime(2020, 10, 17, 12)
    service.is_cancelled = True
    start = datetime(2020, 10, 17, 12)
    sibling_id = uuid4()
    pager_id = uuid4()
    later_service_id = uuid4()
    later_session_id = uuid4()
    db.add_all(
        [
            ChildModel(
                id=sibling_id,
                family_id=child.family_id,
                full_name="Irmã",
                birth_date=date(2018, 11, 20),
                is_active=True,
            ),
            PagerModel(id=pager_id, code="001", is_active=False),
            ServiceModel(
                id=later_service_id,
                name="Outro culto",
                starts_at=datetime(2020, 11, 1, 9),
                ends_at=datetime(2020, 11, 1, 12),
            ),
        ]
    )
    db.flush()
    db.add(
        SessionModel(
            id=later_session_id,
            service_id=later_service_id,
            room_id=session.room_id,
            name="Infantil",
            min_age_years=0,
            max_age_years=10,
            status="open",
        )
    )
    db.flush()

    for index in range(30):
        entered = start + timedelta(minutes=index * 2)
        db.add(
            AttendanceModel(
                id=uuid4(),
                child_id=child_id,
                session_id=session_id,
                checked_in_at=entered,
                checked_out_at=entered + timedelta(minutes=1),
            )
        )
    db.add_all(
        [
            AttendanceModel(
                id=uuid4(),
                child_id=sibling_id,
                session_id=session_id,
                checked_in_at=start + timedelta(hours=1),
                regularized_at=start + timedelta(hours=2),
                regularized_by_user_id=admin_id,
            ),
            AttendanceModel(
                id=uuid4(),
                child_id=sibling_id,
                session_id=session_id,
                checked_in_at=start + timedelta(hours=3),
            ),
            AttendanceModel(
                id=uuid4(),
                child_id=child_id,
                session_id=later_session_id,
                checked_in_at=datetime(2020, 11, 1, 12),
                checked_out_at=datetime(2020, 11, 1, 13),
            ),
            PagerAssignmentModel(
                id=uuid4(),
                pager_id=pager_id,
                family_id=child.family_id,
                service_id=service.id,
                assigned_at=start,
                released_at=start + timedelta(hours=3),
            ),
        ]
    )
    db.commit()

    base = "/api/admin/attendance-history"
    params = {
        "start_date": "2020-10-01",
        "end_date": "2020-10-31",
        "service_id": str(service.id),
        "room_id": str(session.room_id),
        "limit": 1,
        "offset": 1,
    }
    listed = client.get(base, headers=admin, params=params)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 32
    assert len(listed.json()["items"]) == 1

    stats = client.get(f"{base}/statistics", headers=admin, params=params)
    assert stats.status_code == 200, stats.text
    result = stats.json()
    assert result["total_attendances"] == 32
    assert result["unique_children"] == 2
    assert result["service_count"] == 1
    assert result["status_counts"] == {
        "present": 0,
        "pending": 1,
        "checked_out": 30,
        "regularized": 1,
    }
    assert result["by_month"][0]["attendance_count"] == 32
    assert result["by_age"] == [
        {"key": "1", "label": "1 ano", "attendance_count": 2, "unique_children": 1},
        {"key": "5", "label": "5 anos", "attendance_count": 30, "unique_children": 1},
    ]
    child_params = {**params, "child_id": str(child_id)}
    individual = client.get(f"{base}/statistics", headers=admin, params=child_params)
    assert individual.status_code == 200
    assert individual.json()["total_attendances"] == 30

    response = client.get(f"{base}/export", headers=admin, params=params)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["cache-control"] == "no-store"
    assert 'filename="presencas.csv"' in response.headers["content-disposition"]
    records = list(
        csv.DictReader(StringIO(response.content.decode("utf-8-sig")), delimiter=";")
    )
    assert len(records) == 32
    corrected = next(row for row in records if row["Situação"] == "Regularizada")
    assert corrected["Saída"] == ""
    assert corrected["Regularização"]
    assert corrected["Pagers"] == "001"
    assert all(row["Culto cancelado"] == "Sim" for row in records)
    assert all(row["Culto"] != "Outro culto" for row in records)

    response = client.get(
        f"{base}/export", headers=admin, params={**params, "format": "xlsx"}
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].endswith("spreadsheetml.sheet")
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with ZipFile(BytesIO(response.content)) as archive:
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        assert len(sheet.findall(".//s:row", ns)) == 33
        assert sheet.findall(".//s:f", ns) == []
    db.expire_all()
    assert len(db.scalars(select(AttendanceModel)).all()) == 33
    assert len(db.scalars(select(PagerAssignmentModel)).all()) == 1
