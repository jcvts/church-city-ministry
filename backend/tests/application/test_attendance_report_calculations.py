import csv
from dataclasses import replace
from datetime import UTC, date, datetime
from io import BytesIO, StringIO
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

from church_city_kids.application.attendance_history import AttendanceHistoryItem
from church_city_kids.application.attendance_reports import (
    age_at_service,
    build_statistics,
    export_csv,
    export_xlsx,
)


def _item() -> AttendanceHistoryItem:
    return AttendanceHistoryItem(
        attendance_id=uuid4(),
        child_id=uuid4(),
        child_name='=HYPERLINK("https://example.invalid";"Nome")',
        child_birth_date=date(2020, 12, 20),
        child_is_active=False,
        family_id=uuid4(),
        service_id=uuid4(),
        service_name="Culto & crianças",
        service_starts_at=datetime(2026, 12, 19, 21),
        service_is_cancelled=True,
        session_id=uuid4(),
        room_id=uuid4(),
        room_name="Sala 1",
        room_is_active=False,
        checked_in_at=datetime(2026, 12, 20, 0, 5, tzinfo=UTC),
        checked_out_at=None,
        checked_out_by_guardian_id=None,
        checked_out_by_guardian_name=None,
        regularized_at=datetime(2026, 12, 20, 12, tzinfo=UTC),
        regularized_by_user_id=uuid4(),
        regularized_by_username="admin",
        pager_codes=["001", "002"],
        status="regularized",
    )


def test_statistics_count_records_and_unique_children_at_historical_age() -> None:
    first = _item()
    second = replace(
        first,
        attendance_id=uuid4(),
        service_id=uuid4(),
        service_starts_at=datetime(2026, 12, 20, 9),
        service_is_cancelled=False,
        status="checked_out",
    )
    sibling = replace(
        first,
        attendance_id=uuid4(),
        child_id=uuid4(),
        child_birth_date=date(2027, 1, 1),
        status="pending",
    )
    present = replace(
        second,
        attendance_id=uuid4(),
        child_id=uuid4(),
        status="present",
    )
    result = build_statistics([first, second, sibling, present])
    assert result.total_attendances == 4
    assert result.unique_children == 3
    assert result.service_count == 2
    assert result.status_counts == {
        "present": 1,
        "pending": 1,
        "checked_out": 1,
        "regularized": 1,
    }
    assert [group.key for group in result.by_age] == ["5", "6", "unknown"]
    assert [group.attendance_count for group in result.by_age] == [1, 2, 1]
    assert result.by_month[0].key == "2026-12"
    assert result.by_month[0].attendance_count == 4
    assert result.by_month[0].unique_children == 3
    assert result.by_room[0].unique_children == 3
    assert sum(group.attendance_count for group in result.by_service) == 4
    assert result.by_service[-1].label.endswith("Cancelado")
    assert age_at_service(sibling) is None

    empty = build_statistics([])
    assert empty.total_attendances == empty.unique_children == empty.service_count == 0
    assert not empty.by_age and not empty.by_service and not empty.by_month
    assert set(empty.status_counts.values()) == {0}


def test_csv_preserves_data_without_formula_injection_or_invented_checkout() -> None:
    first = _item()
    second = replace(
        first,
        child_name="Maria; Silva\nFilha",
        status="checked_out",
        checked_out_at=datetime(2026, 12, 20, 1, tzinfo=UTC),
        checked_out_by_guardian_name=" +1+1",
        regularized_at=None,
        regularized_by_username=None,
    )
    csv_bytes = export_csv([first, second])
    assert csv_bytes.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(StringIO(csv_bytes.decode("utf-8-sig")), delimiter=";"))
    assert len(rows) == 2
    assert rows[0]["Criança"] == "'" + first.child_name
    assert rows[0]["Entrada"] == "2026-12-19 21:05:00"
    assert rows[0]["Saída"] == ""
    assert rows[0]["Regularização"] == "2026-12-20 09:00:00"
    assert rows[0]["Pagers"] == "001, 002"
    assert rows[0]["Situação"] == "Regularizada"
    assert rows[0]["Idade no culto"] == "5"
    assert rows[1]["Criança"] == second.child_name
    assert rows[1]["Responsável pela retirada"] == "' +1+1"
    assert rows[1]["Regularização"] == ""
    assert rows[1]["Saída"] == "2026-12-19 22:00:00"
    assert len(export_csv([]).decode("utf-8-sig").splitlines()) == 1


def test_xlsx_is_a_real_workbook_with_safe_text_and_filter() -> None:
    item = _item()
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with ZipFile(BytesIO(export_xlsx([item]))) as archive:
        assert archive.testzip() is None
        assert "xl/workbook.xml" in archive.namelist()
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        formula = sheet.findall(".//s:f", ns)
        assert formula == []
        child_cell = sheet.find(".//s:c[@r='A2']", ns)
        assert child_cell is not None
        assert child_cell.attrib["t"] == "inlineStr"
        assert child_cell.findtext("s:is/s:t", namespaces=ns) == item.child_name
        assert sheet.findtext(".//s:c[@r='C2']/s:v", namespaces=ns) == "5"
        assert sheet.findtext(".//s:c[@r='O2']/s:is/s:t", namespaces=ns) == "001, 002"
        assert sheet.find(".//s:autoFilter[@ref='A1:P2']", ns) is not None
        assert len(sheet.findall(".//s:row", ns)) == 2
    with ZipFile(BytesIO(export_xlsx([]))) as archive:
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        assert len(sheet.findall(".//s:row", ns)) == 1
