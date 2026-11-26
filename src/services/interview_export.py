"""Export saved interview snapshots without HTML execution or network assets."""

from __future__ import annotations

import io
import os
from pathlib import Path
from xml.sax.saxutils import escape

from src.interview_config import get_interview_settings
from src.services.interview_errors import InterviewError


def _safe(text) -> str:
    return str(text or "").replace("<", "&lt;").replace(">", "&gt;").replace("\r", "")


def export_markdown(masked_code: str, job_title: str, payload: dict, version: int, contact=None, calculation=None,
                    questions_only: bool = False) -> str:
    lines = ["# Bộ câu hỏi phỏng vấn" if questions_only else "# Phiếu phỏng vấn",
             f"**Ứng viên:** {_safe(masked_code)}", f"**Vị trí:** {_safe(job_title)}",
             f"**Phiên bản:** {version}"]
    if not questions_only:
        lines.extend([f"**Thời lượng:** {payload['durationMinutes']} phút", "", "## Kế hoạch"])
        for block in payload["agenda"]:
            lines.append(f"- {_safe(block['title'])}: {block['durationMinutes']} phút")
    if contact and not questions_only:
        lines.extend(["", "## Thông tin liên hệ"])
        for key, label in [("full_name", "Họ tên"), ("email", "Email"), ("phone", "Số điện thoại")]:
            lines.append(f"- {label}: {_safe(contact.get(key))}")
    lines.extend(["", "## Câu hỏi"])
    for i, q in enumerate(sorted(payload["questions"], key=lambda x: x["orderIndex"]), start=1):
        lines.extend(["", f"### {i}. {_safe(q['questionText'])}", f"**Lý do:** {_safe(q['rationale'])}",
                      f"**Trọng tâm:** {_safe(q['targetSkillOrGap'])}"])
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


def render_pdf(markdown: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    configured = get_interview_settings().pdf_font_path
    candidates = [configured, str(Path(__file__).resolve().parents[1] / "assets/fonts/NotoSans-Regular.ttf"),
                  "C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    font_path = next((p for p in candidates if p and os.path.isfile(p)), None)
    if font_path is None:
        raise InterviewError(503, "INTERVIEW_PDF_FONT_UNAVAILABLE", "Chưa cấu hình font tiếng Việt cho PDF.")
    if "BO01Sans" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("BO01Sans", font_path))
    styles = getSampleStyleSheet()
    normal = ParagraphStyle("InterviewNormal", fontName="BO01Sans", fontSize=9, leading=14, spaceAfter=5,
                            textColor=colors.HexColor("#25344A"), wordWrap="CJK")
    headings = {1: ParagraphStyle("InterviewH1", parent=normal, fontSize=19, leading=26, spaceAfter=14),
                2: ParagraphStyle("InterviewH2", parent=normal, fontSize=13, leading=18, spaceBefore=12, keepWithNext=True),
                3: ParagraphStyle("InterviewH3", parent=normal, fontSize=10, leading=15, spaceBefore=8, keepWithNext=True)}
    _ = styles
    flowables = []
    for line in markdown.splitlines():
        if not line.strip():
            flowables.append(Spacer(1, 4))
            continue
        level = len(line) - len(line.lstrip("#"))
        content = line.lstrip("# ") if level else line
        content = content.replace("**", "")
        flowables.append(Paragraph(escape(content), headings.get(level, normal)))
    result = io.BytesIO()

    def footer(canvas, doc):
        canvas.setFont("BO01Sans", 8)
        canvas.drawRightString(A4[0] - 42, 24, f"BO-01 | {doc.page}")

    SimpleDocTemplate(result, pagesize=A4, rightMargin=42, leftMargin=42, topMargin=36, bottomMargin=40,
                      title="Phiếu phỏng vấn BO-01").build(flowables, onFirstPage=footer, onLaterPages=footer)
    return result.getvalue()
