"""Export saved interview snapshots without HTML execution or network assets."""

from __future__ import annotations

import io
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

from src.interview_config import get_interview_settings
from src.services.interview_errors import InterviewError


def _safe(text) -> str:
    return str(text or "").replace("<", "&lt;").replace(">", "&gt;").replace("\r", "")


def export_markdown(candidate_label: str, job_title: str, payload: dict, version: int, contact=None, calculation=None,
                    questions_only: bool = False) -> str:
    lines = ["# Bộ câu hỏi phỏng vấn" if questions_only else "# Phiếu phỏng vấn",
             f"**Ứng viên:** {_safe(candidate_label)}", f"**Vị trí:** {_safe(job_title)}",
             f"**Phiên bản:** {version}"]
    if not questions_only:
        lines.extend([f"**Thời lượng:** {payload['durationMinutes']} phút", "", "## Kế hoạch"])
        for block in payload["agenda"]:
            lines.append(f"- {_safe(block['title'])}: {block['durationMinutes']} phút")
    if contact and not questions_only:
        lines.extend(["", "## Thông tin liên hệ"])
        for key, label in [("full_name", "Họ tên"), ("email", "Email"), ("phone", "Số điện thoại")]:
            lines.append(f"- {label}: {_safe(contact.get(key))}")
    difficulty_labels = {"easy": "Dễ", "medium": "Vừa", "hard": "Khó"}
    lines.extend(["", "## Câu hỏi"])
    for i, q in enumerate(sorted(payload["questions"], key=lambda x: x["orderIndex"]), start=1):
        diff_label = difficulty_labels.get(str(q.get("difficulty") or ""))
        lines.extend(["", f"### {i}. {_safe(q['questionText'])}", f"**Lý do:** {_safe(q['rationale'])}",
                      f"**Trọng tâm:** {_safe(q['targetSkillOrGap'])}"])
        if diff_label:
            lines.append(f"**Mức độ:** {diff_label}")
        if q.get("contextCitation"):
            lines.append(f"**Căn cứ ({q['citationSource']}):** {_safe(q['contextCitation'])}")
        rubric = q["evaluationRubric"]
        for key, label in [("poor", "Chưa đạt"), ("acceptable", "Đạt"), ("excellent", "Tốt")]:
            lines.append(f"- {label}: {_safe(rubric[key])}")
        lines.extend(["", "Ghi chép: __________________________________________________", ""])
    if payload.get("notes") and not questions_only:
        lines.extend(["## Ghi chú", _safe(payload["notes"])])
    if calculation and not questions_only:
        lines.extend(["", "## Bản tính đãi ngộ đã lưu", f"Policy: {_safe(calculation['policy']['version'])}"])
        for key, label in [("gross", "Gross"), ("net", "Net"), ("pit", "Thuế TNCN"), ("employerTotalCost", "Tổng chi phí doanh nghiệp")]:
            lines.append(f"- {label}: {calculation[key]} VND")
    return "\n".join(lines) + "\n"


def question_pdf_disposition(candidate_name: str) -> str:
    safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', ' ', candidate_name)
    safe_name = " ".join(safe_name.split()).strip(" .")[:100].rstrip(" .")
    if not safe_name:
        raise InterviewError(409, "INTERVIEW_CANDIDATE_NAME_UNAVAILABLE", "Chưa có tên thật của ứng viên để xuất PDF.")
    if safe_name.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        safe_name += "_"
    fallback = unicodedata.normalize("NFKD", safe_name).replace("đ", "d").replace("Đ", "D")
    fallback = fallback.encode("ascii", "ignore").decode("ascii") or "candidate"
    filename = f"{safe_name}.pdf"
    return f'attachment; filename="{fallback}.pdf"; filename*=UTF-8\'\'{quote(filename)}'


def render_pdf(markdown: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import CondPageBreak, HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    configured = get_interview_settings().pdf_font_path
    candidates = [configured, str(Path(__file__).resolve().parents[1] / "assets/fonts/NotoSans-Regular.ttf"),
                  "C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    font_path = next((p for p in candidates if p and os.path.isfile(p)), None)
    if font_path is None:
        raise InterviewError(503, "INTERVIEW_PDF_FONT_UNAVAILABLE", "Chưa cấu hình font tiếng Việt cho PDF.")
    if "BO01Sans" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("BO01Sans", font_path))
    ink = colors.HexColor("#183153")
    muted = colors.HexColor("#607189")
    accent = colors.HexColor("#167A8C")
    pale = colors.HexColor("#F2F7F9")
    rule = colors.HexColor("#D9E3E8")
    body = ParagraphStyle("InterviewBody", fontName="BO01Sans", fontSize=9, leading=13,
                          textColor=ink, wordWrap="CJK")
    title_style = ParagraphStyle("InterviewTitle", parent=body, fontSize=19, leading=25, spaceAfter=7)
    section_style = ParagraphStyle("InterviewSection", parent=body, fontSize=12, leading=17,
                                   spaceBefore=13, spaceAfter=7, keepWithNext=True)
    label_style = ParagraphStyle("InterviewLabel", parent=body, fontSize=7.5, leading=11, textColor=muted)
    value_style = ParagraphStyle("InterviewValue", parent=body, fontSize=9.5, leading=14)
    question_label_style = ParagraphStyle("InterviewQuestionLabel", parent=label_style, textColor=accent,
                                          spaceBefore=10, spaceAfter=12, keepWithNext=True)
    question_style = ParagraphStyle("InterviewQuestion", parent=body, fontSize=10.5, leading=15,
                                    backColor=pale, borderPadding=8, spaceAfter=7, keepWithNext=True)
    detail_style = ParagraphStyle("InterviewDetail", parent=body, fontSize=8.5, leading=12, spaceAfter=4)
    rubric_style = ParagraphStyle("InterviewRubric", parent=body, fontSize=8.5, leading=12, leftIndent=10,
                                  spaceAfter=3)
    flowables = []
    lines = markdown.splitlines()
    if lines and lines[0].startswith("# "):
        flowables.append(Paragraph(escape(lines[0][2:]), title_style))
        flowables.append(HRFlowable(width="100%", thickness=2, color=accent, spaceAfter=10))
        lines = lines[1:]

    metadata = []
    while lines and lines[0].startswith("**"):
        label, _, value = lines.pop(0).replace("**", "").partition(": ")
        metadata.append((label, value))
    if metadata:
        cells = [
            [Paragraph(escape(label.upper()), label_style), Paragraph(escape(value), value_style)]
            for label, value in metadata
        ]
        table = Table(cells, colWidths=[82, A4[0] - 84 - 82], hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), pale),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (0, -1), 11),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, 0), 9),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 9),
            ("TOPPADDING", (0, 1), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -2), 3),
        ]))
        flowables.extend([table, Spacer(1, 5)])

    question_number = 0
    in_questions = False
    for line in lines:
        if not line.strip() or line == "Ghi chép: __________________________________________________":
            continue
        if line.startswith("## "):
            in_questions = line == "## Câu hỏi"
            flowables.append(Paragraph(escape(line[3:]), section_style))
            flowables.append(HRFlowable(width="100%", thickness=0.5, color=rule, spaceAfter=7))
        elif line.startswith("### "):
            in_questions = True
            question_number += 1
            flowables.append(CondPageBreak(155))
            flowables.append(Paragraph(f"CÂU {question_number:02d}", question_label_style))
            question_text = line[4:].partition(". ")[2] or line[4:]
            flowables.append(Paragraph(escape(question_text), question_style))
        elif line.startswith("- ") and in_questions and question_number:
            label, _, value = line[2:].partition(": ")
            flowables.append(Paragraph(
                f'<font color="#167A8C">{escape(label)}:</font> {escape(value)}', rubric_style,
            ))
            if label == "Tốt":
                flowables.append(Paragraph("GHI CHÉP", label_style))
                flowables.append(HRFlowable(width="100%", thickness=0.5, color=rule, spaceBefore=13))
                flowables.append(HRFlowable(width="100%", thickness=0.5, color=rule, spaceBefore=18, spaceAfter=9))
        elif line.startswith("**") and in_questions and question_number:
            label, _, value = line.replace("**", "").partition(": ")
            flowables.append(Paragraph(
                f'<font color="#607189">{escape(label)}:</font> {escape(value)}', detail_style,
            ))
        else:
            flowables.append(Paragraph(escape(line.replace("**", "")), detail_style))
    result = io.BytesIO()

    def footer(canvas, doc):
        canvas.setStrokeColor(rule)
        canvas.line(42, 35, A4[0] - 42, 35)
        canvas.setFont("BO01Sans", 8)
        canvas.setFillColor(muted)
        canvas.drawString(42, 22, "BO-01  |  Tài liệu phỏng vấn")
        canvas.drawRightString(A4[0] - 42, 22, str(doc.page))

    SimpleDocTemplate(result, pagesize=A4, rightMargin=42, leftMargin=42, topMargin=38, bottomMargin=48,
                      title="Phiếu phỏng vấn BO-01").build(flowables, onFirstPage=footer, onLaterPages=footer)
    return result.getvalue()
