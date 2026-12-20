"""Read-only statistics and spreadsheet exports for attendance history."""

import csv
import re
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO, StringIO
from uuid import UUID
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile
from zoneinfo import ZoneInfo

from church_city_kids.application.attendance_history import (
    AttendanceHistoryItem,
    AttendanceStatus,
)


@dataclass(frozen=True)
class HistoryBreakdown:
    key: str
    label: str
    attendance_count: int
    unique_children: int


@dataclass(frozen=True)
class HistoryStatistics:
    total_attendances: int
    unique_children: int
    service_count: int
    status_counts: dict[AttendanceStatus, int]
    by_month: list[HistoryBreakdown]
    by_service: list[HistoryBreakdown]
    by_room: list[HistoryBreakdown]
    by_age: list[HistoryBreakdown]


@dataclass
class _Group:
    key: str
    label: str
    sort_key: str
    attendance_count: int = 0
    child_ids: set[UUID] = field(default_factory=set)

    def add(self, child_id: UUID) -> None:
        self.attendance_count += 1
        self.child_ids.add(child_id)

    def result(self) -> HistoryBreakdown:
        return HistoryBreakdown(
            self.key, self.label, self.attendance_count, len(self.child_ids)
        )


def age_at_service(item: AttendanceHistoryItem) -> int | None:
    birthday = item.child_birth_date
    service_date = item.service_starts_at.date()
    if birthday > service_date:
        return None
    return (
        service_date.year
        - birthday.year
        - ((service_date.month, service_date.day) < (birthday.month, birthday.day))
    )


def _add_group(
    groups: dict[str, _Group],
    key: str,
    label: str,
    sort_key: str,
    child_id: UUID,
) -> None:
    if key not in groups:
        groups[key] = _Group(key, label, sort_key)
    groups[key].add(child_id)


def _breakdown(
    groups: dict[str, _Group], *, reverse: bool = False
) -> list[HistoryBreakdown]:
    return [
        group.result()
        for group in sorted(
            groups.values(), key=lambda group: group.sort_key, reverse=reverse
        )
    ]


def build_statistics(items: list[AttendanceHistoryItem]) -> HistoryStatistics:
    counts: dict[AttendanceStatus, int] = {
        "present": 0,
        "pending": 0,
        "checked_out": 0,
        "regularized": 0,
    }
    months: dict[str, _Group] = {}
    services: dict[str, _Group] = {}
    rooms: dict[str, _Group] = {}
    ages: dict[str, _Group] = {}
    child_ids: set[UUID] = set()
    for item in items:
        counts[item.status] += 1
        child_ids.add(item.child_id)

        month = item.service_starts_at.strftime("%Y-%m")
        _add_group(
            months,
            month,
            item.service_starts_at.strftime("%m/%Y"),
            month,
            item.child_id,
        )

        service_key = str(item.service_id)
        label = f"{item.service_name} — {item.service_starts_at:%d/%m/%Y %H:%M}"
        if item.service_is_cancelled:
            label += " · Cancelado"
        _add_group(
            services,
            service_key,
            label,
            f"{item.service_starts_at.isoformat()} {service_key}",
            item.child_id,
        )

        room_label = item.room_name + ("" if item.room_is_active else " · Inativa")
        _add_group(
            rooms,
            str(item.room_id),
            room_label,
            f"{room_label.casefold()} {item.room_id}",
            item.child_id,
        )

        age = age_at_service(item)
        if age is None:
            _add_group(ages, "unknown", "Indeterminada", "z", item.child_id)
        else:
            label = "1 ano" if age == 1 else f"{age} anos"
            _add_group(ages, str(age), label, f"{age:04d}", item.child_id)

    return HistoryStatistics(
        total_attendances=len(items),
        unique_children=len(child_ids),
        service_count=len(services),
        status_counts=counts,
        by_month=_breakdown(months, reverse=True),
        by_service=_breakdown(services, reverse=True),
        by_room=_breakdown(rooms),
        by_age=_breakdown(ages),
    )


_STATUS_LABELS: dict[AttendanceStatus, str] = {
    "present": "Presente",
    "pending": "Pendente",
    "checked_out": "Retirada registrada",
    "regularized": "Regularizada",
}

_HEADERS = (
    "Criança",
    "Nascimento",
    "Idade no culto",
    "Criança ativa",
    "Culto",
    "Data e hora do culto",
    "Culto cancelado",
    "Sala",
    "Sala ativa",
    "Entrada",
    "Saída",
    "Responsável pela retirada",
    "Regularização",
    "Usuário da regularização",
    "Pagers",
    "Situação",
)
ReportCell = str | int
ReportRow = tuple[ReportCell, ...]
_LOCAL_ZONE = ZoneInfo("America/Maceio")


def _local_event(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.astimezone(_LOCAL_ZONE).strftime("%Y-%m-%d %H:%M:%S")


def _yes_no(value: bool) -> str:
    return "Sim" if value else "Não"


def _record_row(item: AttendanceHistoryItem) -> ReportRow:
    age = age_at_service(item)
    return (
        item.child_name,
        item.child_birth_date.isoformat(),
        age if age is not None else "",
        _yes_no(item.child_is_active),
        item.service_name,
        item.service_starts_at.strftime("%Y-%m-%d %H:%M:%S"),
        _yes_no(item.service_is_cancelled),
        item.room_name,
        _yes_no(item.room_is_active),
        _local_event(item.checked_in_at),
        _local_event(item.checked_out_at),
        item.checked_out_by_guardian_name or "",
        _local_event(item.regularized_at),
        item.regularized_by_username or "",
        ", ".join(item.pager_codes),
        _STATUS_LABELS[item.status],
    )


def _csv_cell(value: ReportCell) -> ReportCell:
    # Quoting alone does not prevent spreadsheet formula interpretation.
    if isinstance(value, str) and (
        value.startswith(("\t", "\r", "\n"))
        or value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
    ):
        return "'" + value
    return value


def export_csv(items: list[AttendanceHistoryItem]) -> bytes:
    output = StringIO(newline="")
    writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_ALL)
    writer.writerow(_HEADERS)
    for item in items:
        writer.writerow([_csv_cell(value) for value in _record_row(item)])
    return output.getvalue().encode("utf-8-sig")


class ReportTooLargeError(ValueError):
    pass


# Minimal standards-based XLSX: one real worksheet, no external dependency.
# All text is explicitly inlineStr, never an Excel formula.
_XML_HEADER = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CONTENT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_XML_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _xml_text(value: str) -> str:
    cleaned = _XML_INVALID.sub("\ufffd", value)
    # Preserve literal OOXML escape-looking sequences (e.g. a child name).
    cleaned = re.sub(r"_(?=x[0-9a-fA-F]{4}_)", "_x005F_", cleaned)
    return escape(cleaned)


def _worksheet_row(number: int, values: ReportRow) -> str:
    cells: list[str] = []
    for index, value in enumerate(values):
        # The 16 report columns are A through P.
        ref = f"{chr(ord('A') + index)}{number}"
        if isinstance(value, int):
            cells.append(f'<c r="{ref}" t="n"><v>{value}</v></c>')
        else:
            cells.append(
                f'<c r="{ref}" t="inlineStr"><is>'
                f'<t xml:space="preserve">{_xml_text(value)}</t></is></c>'
            )
    return f'<row r="{number}">{"".join(cells)}</row>'


def export_xlsx(items: list[AttendanceHistoryItem]) -> bytes:
    if len(items) > 1_048_575:
        raise ReportTooLargeError("Filter a smaller period for Excel export.")

    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            _XML_HEADER + f'<Types xmlns="{_CONTENT_NS}">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-'
            'package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.'
            'openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "_rels/.rels",
            _XML_HEADER + f'<Relationships xmlns="{_PACKAGE_REL_NS}">'
            f'<Relationship Id="rId1" Type="{_REL_NS}/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/workbook.xml",
            _XML_HEADER + f'<workbook xmlns="{_MAIN_NS}" xmlns:r="{_REL_NS}">'
            '<sheets><sheet name="Presenças" sheetId="1" r:id="rId1"/>'
            "</sheets></workbook>",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            _XML_HEADER + f'<Relationships xmlns="{_PACKAGE_REL_NS}">'
            f'<Relationship Id="rId1" Type="{_REL_NS}/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>',
        )
        # Stream XML into the ZIP, avoiding a second in-memory copy of all cells.
        with archive.open("xl/worksheets/sheet1.xml", "w") as sheet:
            sheet.write(
                (
                    _XML_HEADER + f'<worksheet xmlns="{_MAIN_NS}">'
                    '<sheetViews><sheetView workbookViewId="0">'
                    '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
                    'state="frozen"/></sheetView></sheetViews>'
                    '<cols><col min="1" max="16" width="23" customWidth="1"/></cols>'
                    "<sheetData>"
                ).encode("utf-8")
            )
            sheet.write(_worksheet_row(1, _HEADERS).encode("utf-8"))
            for number, item in enumerate(items, 2):
                sheet.write(_worksheet_row(number, _record_row(item)).encode("utf-8"))
            sheet.write(
                (
                    f'</sheetData><autoFilter ref="A1:P{len(items) + 1}"/></worksheet>'
                ).encode()
            )
    return output.getvalue()
