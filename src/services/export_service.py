"""Export Service (US-15 / UC-04) — xuất bảng xếp hạng Shortlist ra CSV (UTF-8 BOM) hoặc Excel (.xlsx).

Nguyên tắc Blind Mode:
- Mặc định (`blind_mode=True`) tuyệt đối KHÔNG xuất họ tên thật, email, SĐT hay tên file gốc có thể lộ danh tính.
- Chỉ khi `blind_mode=False` (dành cho HR Manager / Admin) mới bổ sung cột PII, và chỉ điền cho hồ sơ đã `FINAL_SHORTLISTED`.
- `.xlsx` ưu tiên dùng `openpyxl` nếu có, tự động fallback sang trình tạo OOXML thuần stdlib (`zipfile` + XML) để không bao giờ lỗi thiếu package.
"""

from __future__ import annotations

import csv
import io
import zipfile
from typing import Any
from xml.sax.saxutils import escape

from src.models.screening import Screening
from src.services.hitl_service import (
    HITLStatus,
    compute_warning_flags,
    derive_hitl_status,
    get_draft_override,
    is_score_overridden,
)

HITL_STATUS_EXPORT_LABELS: dict[str, str] = {
    HITLStatus.PENDING_REVIEW.value: "Chờ sơ duyệt",
    HITLStatus.PROPOSED_SHORTLIST.value: "Đề xuất Shortlist",
    HITLStatus.PROPOSED_REJECT.value: "Đề xuất Loại",
    HITLStatus.FINAL_SHORTLISTED.value: "Đã chốt Shortlist",
    HITLStatus.FINAL_REJECTED.value: "Đã chốt Loại",
    HITLStatus.RETURNED_TO_PENDING.value: "Trả lại sơ duyệt",
}

FLAG_EXPORT_LABELS: dict[str, str] = {
    "knockout_failed": "Loại Vòng 1 (Hard Gate)",
    "date_overlap": "Trùng thời gian công tác",
    "employment_gap": "Khoảng trống việc làm",
    "salary_exceeded": "Vượt trần ngân sách",
    "pending_override": "Chờ duyệt sửa điểm",
    "anomaly_other": "Cảnh báo bất thường khác",
}

VERDICT_EXPORT_LABELS: dict[str, str] = {
    "strong_match": "Strong Match",
    "potential_match": "Potential Match",
    "not_fit": "Not Fit",
    "uncertain": "Uncertain",
}

_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n")


def sanitize_spreadsheet_cell(value: Any) -> Any:
    """Chống CSV / Excel Formula Injection (CWE-1236) trên dữ liệu trích xuất từ CV hoặc người dùng nhập."""
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip()
    if value.startswith(_FORMULA_TRIGGERS) or stripped.startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


def _sanitize_row(row: list[Any]) -> list[Any]:
    return [sanitize_spreadsheet_cell(cell) for cell in row]


def build_export_rows(
    screenings: list[Screening],
    *,
    blind_mode: bool = True,
    contacts: dict | None = None,
) -> tuple[list[str], list[list[Any]]]:
    """Chuẩn bị tiêu đề cột và dữ liệu từng dòng cho CSV / XLSX."""
    headers = [
        "Hạng",
        "Mã ứng viên (Ẩn danh)",
        "Vòng 1 (Hard Gate)",
        "Điểm Kỹ năng",
        "Điểm Kinh nghiệm",
        "Điểm Học vấn",
        "Điểm Lĩnh vực",
        "Tổng điểm",
        "Điểm đề xuất (Override)",
        "Kết luận AI",
        "Trạng thái HITL",
        "Cờ cảnh báo",
        "Chức danh & Kinh nghiệm",
        "Kỹ năng khớp JD",
        "Điểm thiếu / Cần hỏi sâu",
        "Ghi chú duyệt",
    ]
    if not blind_mode:
        headers.extend(["Họ và tên (Mở khóa)", "Email (Mở khóa)", "SĐT (Mở khóa)"])

    rows: list[list[Any]] = []
    for s in screenings:
        hitl_status = derive_hitl_status(s)
        flags = compute_warning_flags(s)
        flag_text = "; ".join(FLAG_EXPORT_LABELS.get(c, c) for c in flags) if flags else "Không"
        ov = get_draft_override(s)
        proposed_score = ""
        if ov and ov.get("status") == "pending":
            p_val = (ov.get("proposed_scores") or {}).get("overall_score")
            if p_val is not None:
                proposed_score = f"{float(p_val):.1f} (Chờ duyệt)"
        elif is_score_overridden(s):
            proposed_score = f"{float(s.overall_score):.1f} (Đã duyệt)"

        bd = dict(s.score_breakdown) if isinstance(s.score_breakdown, dict) else {}
        raw_pd = getattr(s.resume, "parsed_data", None) if s.resume else None
        pd = dict(raw_pd) if isinstance(raw_pd, dict) else {}
        title = pd.get("current_title") or (getattr(s.candidate, "current_title", None) if s.candidate else None) or ""
        exp_years = float(
            pd.get(
                "total_experience_years",
                getattr(s.candidate, "total_experience_years", 0.0) if s.candidate else 0.0,
            )
            or 0.0
        )
        profile_summary = f"{title} ({exp_years:g} năm KN)".strip() if title else (f"{exp_years:g} năm KN" if exp_years > 0 else "")
        matched_skills = [str(x) for x in (bd.get("matched_mandatory_skills") or [])]
        missing_skills = [str(x) for x in (bd.get("missing_mandatory_skills") or [])]
        focus_items = [*(f"Thiếu: {m}" for m in missing_skills), *(FLAG_EXPORT_LABELS.get(c, c) for c in flags if c != "pending_override")]

        row: list[Any] = [
            s.rank_position if s.rank_position is not None else "",
            s.masked_code or "UNKNOWN",
            "Đạt" if s.knockout_passed else f"Loại ({len(s.knockout_reasons)})",
            round(float(s.skill_score), 1),
            round(float(s.experience_score), 1),
            round(float(s.education_score), 1),
            round(float(s.domain_score), 1),
            round(float(s.overall_score), 1),
            proposed_score,
            VERDICT_EXPORT_LABELS.get(s.ai_verdict.value, s.ai_verdict.value),
            HITL_STATUS_EXPORT_LABELS.get(hitl_status.value, hitl_status.value),
            flag_text,
            profile_summary,
            ", ".join(matched_skills),
            "; ".join(focus_items) if focus_items else "Đủ kỹ năng bắt buộc — đào sâu thực chiến",
            (s.reviewer_notes or "").replace("\n", " ").strip(),
        ]
        if not blind_mode:
            unlocked = hitl_status == HITLStatus.FINAL_SHORTLISTED
            if unlocked and s.candidate is not None:
                contact = (contacts or {}).get(s.id)
                if contact is not None:
                    row.extend([contact.get("full_name", ""), contact.get("email", ""), contact.get("phone") or ""])
                else:
                    row.extend([s.candidate.full_name, s.candidate.email, s.candidate.phone or ""])
            else:
                row.extend(["[ẨN DANH]", "[ẨN DANH]", "[ẨN DANH]"])
        rows.append(_sanitize_row(row))

    return headers, rows


def render_csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    """Sinh CSV UTF-8 có BOM để mở trực tiếp trên Microsoft Excel không lỗi tiếng Việt."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(_sanitize_row(headers))
    writer.writerows(_sanitize_row(r) for r in rows)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _col_letter(col_idx: int) -> str:
    """Chuyển chỉ số cột (1-based) thành chữ cái Excel (A, B, ..., AA)."""
    letters: list[str] = []
    n = col_idx
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def _render_xlsx_stdlib(headers: list[str], rows: list[list[Any]], sheet_name: str) -> bytes:
    """Tạo file .xlsx OOXML hợp lệ chỉ bằng stdlib (zipfile + XML), mở mượt trên Excel/Sheets."""
    safe_sheet = (sheet_name or "Shortlist")[:31].replace("/", "-").replace("\\", "-").replace(":", "-")

    all_rows = [headers, *rows]
    sheet_rows_xml: list[str] = []
    for r_idx, row in enumerate(all_rows, start=1):
        cells_xml: list[str] = []
        style = ' s="1"' if r_idx == 1 else ""
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cells_xml.append(f'<c r="{ref}"{style}><v>{val}</v></c>')
            else:
                text = escape(str("" if val is None else val))
                cells_xml.append(f'<c r="{ref}" t="inlineStr"{style}><is><t>{text}</t></is></c>')
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    # Ước lượng độ rộng cột tự động
    cols_xml: list[str] = []
    for c_idx in range(1, len(headers) + 1):
        max_len = max((len(str(r[c_idx - 1])) for r in all_rows if c_idx - 1 < len(r)), default=10)
        width = min(45, max(12, max_len + 3))
        cols_xml.append(f'<col min="{c_idx}" max="{c_idx}" width="{width}" customWidth="1"/>')

    worksheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<cols>{''.join(cols_xml)}</cols>"
        f"<sheetData>{''.join(sheet_rows_xml)}</sheetData>"
        "</worksheet>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF1E293B"/><bgColor indexed="64"/></patternFill></fill>'
        "</fills>"
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        "</cellXfs>"
        "</styleSheet>"
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{escape(safe_sheet)}" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )

    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        "</Types>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", worksheet_xml)
    return buf.getvalue()


def render_xlsx_bytes(headers: list[str], rows: list[list[Any]], *, sheet_name: str = "Shortlist") -> bytes:
    """Sinh file Excel .xlsx (ưu tiên openpyxl nếu đã cài, fallback sang OOXML stdlib)."""
    safe_headers = _sanitize_row(headers)
    safe_rows = [_sanitize_row(r) for r in rows]
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        wb = Workbook()
        ws = wb.active
        ws.title = (sheet_name or "Shortlist")[:31]
        ws.append(safe_headers)
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        for cell in ws[1]:
            cell.font = header_font
            cell.fill = header_fill
        for r in safe_rows:
            ws.append(r)
        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(45, max(12, max_len + 3))
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    except ImportError:
        return _render_xlsx_stdlib(safe_headers, safe_rows, sheet_name)
