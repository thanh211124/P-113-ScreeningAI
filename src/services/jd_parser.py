"""JD parser — đọc JD (PDF / DOCX / Text) và trích tiêu chí sàng lọc. UC-02.

Đây là tầng rule-based (baseline). Tầng AI hiểu ngữ cảnh nằm ở `src/services/jd_ai_parser.py`:
nó chạy parser này trước, rồi dùng LLM để bổ sung/sửa, và lùi về kết quả ở đây khi không có AI.

Vì sao baseline rule-based:
- Template phải chạy được khi chưa có OPENAI_API_KEY (mock-first).
- Số năm kinh nghiệm, khoảng lương là dữ kiện số — nguyên tắc dự án "No LLM arithmetic":
  bóc bằng regex xác định, kiểm thử được, không hallucinate.
- Recruiter vẫn xem lại `warnings` trước khi mở đợt (HITL), nên parser ưu tiên
  "không chắc thì để trống + cảnh báo" thay vì đoán.

Kỹ năng: so khớp theo từ điển (StandardSkill trong DB + từ vựng có sẵn bên dưới),
không sinh kỹ năng mới ngoài từ điển → chống hallucination ở bước sau.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any
from xml.etree import ElementTree

from src.models.campaign import JDSourceType
from src.models.job import EmploymentType, JobLevel

RULE_BASED_PARSER = "rule_based_v1"
MIN_JD_TEXT_LENGTH = 50
MAX_JD_TEXT_LENGTH = 100_000
# Chặn zip bomb: document.xml của 1 JD thực tế chỉ vài trăm KB.
MAX_DOCX_XML_BYTES = 20 * 1024 * 1024


class JDParseError(ValueError):
    """Lỗi đọc JD — `code` là mã lỗi trả về client (khớp convention detail=CODE của API)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# -----------------------------------------------------------------------------
# 1. Trích text theo định dạng
# -----------------------------------------------------------------------------

_TEXT_EXTENSIONS = (".txt", ".md", ".text")
_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")


def _is_image_bytes(content: bytes) -> bool:
    """Nhận diện ảnh PNG / JPEG / WEBP bằng magic bytes."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if content.startswith(b"\xff\xd8\xff"):
        return True
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return True
    return False


def detect_source_type(
    filename: str | None,
    content: bytes,
    *,
    allow_images: bool = False,
) -> JDSourceType:
    """Nhận diện định dạng bằng magic bytes (không tin đuôi file / content-type từ client)."""
    name = (filename or "").lower()
    if content.startswith(b"%PDF"):
        return JDSourceType.PDF
    if allow_images and _is_image_bytes(content):
        return JDSourceType.IMAGE
    if content.startswith(b"PK\x03\x04"):
        if name.endswith(".docx") or _is_docx_zip(content):
            return JDSourceType.DOCX
        raise JDParseError("UNSUPPORTED_JD_FORMAT", "File nén không phải DOCX hợp lệ.")
    if name.endswith(".doc") or content.startswith(b"\xd0\xcf\x11\xe0"):
        raise JDParseError(
            "UNSUPPORTED_JD_FORMAT",
            "Định dạng .doc (Word 97-2003) chưa được hỗ trợ. Vui lòng lưu lại dưới dạng .docx hoặc PDF.",
        )
    if not name or name.endswith(_TEXT_EXTENSIONS):
        return JDSourceType.TEXT
    if allow_images and name.endswith(_IMAGE_EXTENSIONS):
        raise JDParseError("CORRUPTED_JD_FILE", "File ảnh bị hỏng hoặc không đúng định dạng PNG/JPG/WEBP.")
    supported_msg = (
        "Chỉ hỗ trợ CV dạng PDF, DOCX, Text (.txt, .md) hoặc Ảnh (.png, .jpg, .webp)."
        if allow_images
        else "Chỉ hỗ trợ JD dạng PDF, DOCX hoặc Text (.txt, .md)."
    )
    raise JDParseError("UNSUPPORTED_JD_FORMAT", supported_msg)


def _is_docx_zip(content: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            return "word/document.xml" in zf.namelist()
    except zipfile.BadZipFile:
        return False


def extract_text_with_meta(
    content: bytes,
    source_type: JDSourceType,
    *,
    enable_ocr: bool = True,
) -> tuple[str, bool, str | None]:
    """Trích xuất văn bản kèm metadata OCR: `(normalized_text, used_ocr, ocr_engine)`."""
    if not content:
        raise JDParseError("EMPTY_JD_FILE", "File JD rỗng.")
    if source_type == JDSourceType.PDF:
        text, used_ocr, engine = _extract_pdf_with_meta(content, enable_ocr=enable_ocr)
        return normalize_text(text), used_ocr, engine
    if source_type == JDSourceType.IMAGE:
        if not enable_ocr:
            raise JDParseError("JD_NO_TEXT_LAYER", "File ảnh cần bật OCR để trích xuất văn bản.")
        from src.services.ocr_service import extract_image_text_with_ocr

        ocr_res = extract_image_text_with_ocr(content)
        normalized = normalize_text(ocr_res.text)
        if len(normalized) < MIN_JD_TEXT_LENGTH:
            raise JDParseError(
                "JD_NO_TEXT_LAYER",
                "Không thể OCR đủ nội dung từ file ảnh (ảnh quá mờ hoặc thiếu chữ). Vui lòng tải ảnh nét hơn hoặc PDF.",
            )
        return normalized, ocr_res.used_ocr, ocr_res.engine
    if source_type == JDSourceType.DOCX:
        return normalize_text(_extract_docx(content)), False, None
    return normalize_text(_decode_text(content)), False, None


def extract_text(content: bytes, source_type: JDSourceType) -> str:
    text, _, _ = extract_text_with_meta(content, source_type, enable_ocr=True)
    return text


def extract_pdf_bundle_data(
    content: bytes,
    *,
    enable_ocr: bool = True,
    max_links: int = 0,
) -> tuple[str, bool, str | None, list[tuple[str, str]]]:
    """Đọc PDF đúng 1 lượt `pymupdf.open`: trích native text, render sẵn trang scan & thu thập link nhúng."""
    import pymupdf  # import muộn để module dùng được khi chỉ parse text

    from src.config import get_settings
    from src.services.ocr_service import (
        PYMUPDF_LOCK,
        pixmap_to_jpeg_bytes,
        run_ocr_on_page_slots,
    )

    settings = get_settings()
    min_page_chars = settings.ocr_min_page_chars
    ocr_active = enable_ocr and settings.ocr_enabled and (settings.ocr_engine or "auto") != "off"
    max_ocr_pages = settings.ocr_max_pages
    dpi = settings.ocr_dpi

    pages: list[str] = []
    page_slots: list[tuple[str, bytes | None]] = []
    embedded_links: list[tuple[str, str]] = []
    warnings: list[str] = []
    has_scanned_page = False
    queued_ocr_pages = 0
    total_pages = 0

    try:
        with PYMUPDF_LOCK:
            with pymupdf.open(stream=content, filetype="pdf") as doc:
                if doc.needs_pass:
                    raise JDParseError("ENCRYPTED_JD_FILE", "File PDF có mật khẩu, không đọc được.")
                total_pages = doc.page_count
                for page in doc:
                    p_text = page.get_text("text", sort=True) or ""
                    stripped = p_text.strip()
                    pages.append(p_text)

                    if len(stripped) < min_page_chars:
                        has_scanned_page = True
                        if ocr_active and queued_ocr_pages < max_ocr_pages:
                            pix = page.get_pixmap(dpi=dpi, alpha=False)
                            try:
                                page_img = pixmap_to_jpeg_bytes(pix)
                            finally:
                                pix = None
                            page_slots.append((stripped, page_img))
                            queued_ocr_pages += 1
                        else:
                            if ocr_active and queued_ocr_pages == max_ocr_pages:
                                warnings.append(
                                    f"PDF scan vượt quá giới hạn {max_ocr_pages} trang OCR — các trang sau được bỏ qua."
                                )
                                queued_ocr_pages += 1
                            page_slots.append((stripped, None))
                    else:
                        page_slots.append((stripped, None))

                    if max_links > 0 and len(embedded_links) < max_links:
                        try:
                            for link in page.get_links():
                                uri = str(link.get("uri") or "")
                                if not uri.lower().startswith(("http://", "https://")):
                                    continue
                                anchor = ""
                                rect = link.get("from")
                                if rect is not None:
                                    anchor = (page.get_textbox(rect) or "").strip()
                                embedded_links.append((uri, re.sub(r"\s+", " ", anchor)[:200]))
                                if len(embedded_links) >= max_links:
                                    break
                        except Exception:  # noqa: BLE001 — link nhúng chỉ là thông tin phụ
                            pass

            if has_scanned_page or max_links > 0:
                try:
                    pymupdf.TOOLS.store_shrink(100)
                except Exception:  # noqa: BLE001
                    pass
    except JDParseError:
        raise
    except Exception as exc:  # pymupdf ném nhiều loại lỗi khác nhau cho file hỏng
        raise JDParseError("CORRUPTED_JD_FILE", "File PDF bị hỏng hoặc không đọc được.") from exc

    text = "\n".join(pages)
    if (has_scanned_page or len(text.strip()) < MIN_JD_TEXT_LENGTH) and ocr_active:
        ocr_res = run_ocr_on_page_slots(
            page_slots,
            total_pages=total_pages,
            warnings=warnings,
            min_page_chars=min_page_chars,
        )
        warnings = list(ocr_res.warnings)
        if len(ocr_res.text.strip()) > len(text.strip()):
            text = ocr_res.text
            if len(text.strip()) >= MIN_JD_TEXT_LENGTH:
                return normalize_text(text), ocr_res.used_ocr, ocr_res.engine, embedded_links

    if len(text.strip()) < MIN_JD_TEXT_LENGTH:
        extra = f" ({'; '.join(warnings)})" if warnings else ""
        raise JDParseError(
            "JD_NO_TEXT_LAYER",
            f"PDF không có lớp văn bản (bản scan không đọc được chữ){extra}. Vui lòng tải bản scan rõ nét hơn hoặc PDF xuất từ Word.",
        )
    return normalize_text(text), False, None, embedded_links


def _extract_pdf_with_meta(content: bytes, *, enable_ocr: bool = True) -> tuple[str, bool, str | None]:
    text, used_ocr, engine, _ = extract_pdf_bundle_data(content, enable_ocr=enable_ocr, max_links=0)
    return text, used_ocr, engine


def _extract_pdf(content: bytes) -> str:
    text, _, _ = _extract_pdf_with_meta(content, enable_ocr=True)
    return text


_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _extract_docx(content: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            info = zf.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                raise JDParseError("JD_FILE_TOO_LARGE", "Nội dung DOCX quá lớn.")
            xml_bytes = zf.read(info)
        root = ElementTree.fromstring(xml_bytes)
    except JDParseError:
        raise
    except (KeyError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise JDParseError("CORRUPTED_JD_FILE", "File DOCX bị hỏng hoặc không đọc được.") from exc

    lines: list[str] = []
    # Duyệt mọi đoạn (kể cả trong bảng) theo đúng thứ tự tài liệu.
    for para in root.iter(f"{_W_NS}p"):
        parts: list[str] = []
        for node in para.iter():
            if node.tag == f"{_W_NS}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{_W_NS}tab":
                parts.append("\t")
            elif node.tag in (f"{_W_NS}br", f"{_W_NS}cr"):
                parts.append("\n")
        line = "".join(parts)
        is_list_item = para.find(f"{_W_NS}pPr/{_W_NS}numPr") is not None
        lines.append(f"- {line}" if is_list_item and line.strip() else line)
    return "\n".join(lines)


def _decode_text(content: bytes) -> str:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16")
    for encoding in ("utf-8-sig", "cp1258"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")


def normalize_text(text: str) -> str:
    """NFC (tiếng Việt dựng sẵn), bỏ ký tự điều khiển, gộp dòng trống thừa."""
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in text.split("\n")]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


# -----------------------------------------------------------------------------
# 2. Trích tiêu chí
# -----------------------------------------------------------------------------

# (tên chuẩn, aliases). Bổ sung cho StandardSkill trong DB; DB được ưu tiên khi trùng tên.
DEFAULT_SKILL_VOCABULARY: list[tuple[str, list[str]]] = [
    ("Python", ["Python3"]),
    ("Java", []),
    ("JavaScript", ["JS", "ES6"]),
    ("TypeScript", ["TS"]),
    ("C++", ["CPP"]),
    ("C#", ["CSharp"]),
    ("Golang", []),
    ("PHP", []),
    ("Ruby", []),
    ("Kotlin", []),
    ("Swift", []),
    ("SQL", ["T-SQL", "PL/SQL"]),
    ("PostgreSQL", ["Postgres"]),
    ("MySQL", []),
    ("MongoDB", ["Mongo"]),
    ("Redis", []),
    ("React", ["ReactJS", "React.js"]),
    ("Vue.js", ["VueJS", "Vue"]),
    ("Angular", []),
    ("Next.js", ["NextJS"]),
    ("Node.js", ["NodeJS"]),
    ("FastAPI", ["Fast API"]),
    ("Django", []),
    ("Flask", []),
    ("Spring Boot", ["Spring"]),
    (".NET", ["ASP.NET", "dotnet"]),
    ("Docker", []),
    ("Kubernetes", ["K8s"]),
    ("AWS", ["Amazon Web Services"]),
    ("Azure", []),
    ("GCP", ["Google Cloud"]),
    ("Git", ["GitHub", "GitLab"]),
    ("Linux", []),
    ("CI/CD", []),
    ("REST API", ["RESTful", "RESTful API"]),
    ("GraphQL", []),
    ("Machine Learning", ["ML", "Học máy"]),
    ("Deep Learning", ["Học sâu"]),
    ("NLP", ["Natural Language Processing", "Xử lý ngôn ngữ tự nhiên"]),
    ("LLM", ["Large Language Model", "Large Language Models"]),
    ("LangChain", []),
    ("LangGraph", []),
    ("PyTorch", []),
    ("TensorFlow", []),
    ("Pandas", []),
    ("Data Analysis", ["Phân tích dữ liệu"]),
    ("Excel", ["MS Excel", "Microsoft Excel"]),
    ("Power BI", ["PowerBI"]),
    ("Tableau", []),
    ("Figma", []),
    ("Agile", []),
    ("Scrum", []),
    ("English", ["Tiếng Anh", "IELTS", "TOEIC"]),
    ("Japanese", ["Tiếng Nhật", "JLPT"]),
    ("Accounting", ["Kế toán"]),
    ("Communication", ["Giao tiếp", "Kỹ năng giao tiếp"]),
    ("Teamwork", ["Làm việc nhóm"]),
]

# Heading → section. So khớp đầu dòng, không phân biệt hoa thường.
_SECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "nice_to_have",
        re.compile(r"^(ưu tiên|điểm cộng|nice[- ]to[- ]have|preferred|bonus|plus|là lợi thế)", re.I),
    ),
    (
        "requirements",
        re.compile(
            r"^(yêu cầu|requirements?|qualifications?|tiêu chuẩn|kỹ năng|skills?|what you need|must[- ]have)",
            re.I,
        ),
    ),
    (
        "responsibilities",
        re.compile(
            r"^(mô tả công việc|nhiệm vụ|trách nhiệm|responsibilit|job description|công việc|what you will do)",
            re.I,
        ),
    ),
    ("benefits", re.compile(r"^(quyền lợi|phúc lợi|benefits?|chế độ đãi ngộ|what we offer)", re.I)),
]

_FIELD_PATTERNS: dict[str, re.Pattern[str]] = {
    "title": re.compile(r"^(?:vị trí(?: tuyển dụng)?|chức danh|job title|position|title)\s*[:：\-–]\s*(.+)$", re.I),
    "location": re.compile(
        r"^(?:địa điểm(?: làm việc)?|nơi làm việc|location|work location|địa chỉ)\s*[:：\-–]\s*(.+)$", re.I
    ),
    "department": re.compile(r"^(?:phòng ban|bộ phận|department|team)\s*[:：\-–]\s*(.+)$", re.I),
}

_NUM = r"\d+(?:[.,]\d+)?"
_EXP_RANGE = re.compile(
    rf"(?:từ\s*)?({_NUM})\s*(?:\+|trở lên|or more)?\s*(?:-|–|~|đến|to)\s*({_NUM})\s*(?:năm|years?|yrs?)",
    re.I,
)
_EXP_SINGLE = re.compile(rf"({_NUM})\s*(\+)?\s*(?:năm|years?|yrs?)", re.I)
_EXP_CONTEXT = re.compile(r"kinh nghiệm|experience|exp\b|làm việc", re.I)
_NO_EXP = re.compile(
    r"không (?:yêu cầu|cần) kinh nghiệm|chưa có kinh nghiệm|no (?:prior )?experience (?:required|needed)|"
    r"fresh graduate|sinh viên (?:năm cuối|mới tốt nghiệp)|mới ra trường",
    re.I,
)

# "6 tháng kinh nghiệm", "1 năm 6 tháng" — quy đổi tháng → năm bằng code.
_EXP_YEAR_MONTH = re.compile(rf"({_NUM})\s*(?:năm|years?)\s*(?:và\s*|and\s*)?({_NUM})\s*(?:tháng|months?)", re.I)
_EXP_MONTHS = re.compile(rf"({_NUM})\s*(\+)?\s*(?:tháng|months?)", re.I)

# GPA: "GPA từ 3.2/4", "GPA >= 7.0", "điểm trung bình tích luỹ tối thiểu 2.8 / 4.0"
_GPA = re.compile(
    r"(?:gpa|cpa|điểm trung bình(?: tích lu[ỹy])?|điểm tốt nghiệp)\s*"
    r"(?:\(?[^\d\n]{0,25}?\)?)\s*(\d+(?:[.,]\d+)?)\s*(?:/\s*(\d+(?:[.,]\d+)?))?",
    re.I,
)

# Chứng chỉ phổ biến có điểm/bậc; chứng chỉ khác (AWS, PMP, CPA...) do AI bóc.
_CERT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("IELTS", re.compile(r"\bIELTS\b[^\d\n]{0,15}(\d(?:[.,]\d)?)?", re.I)),
    ("TOEIC", re.compile(r"\bTOEIC\b[^\d\n]{0,15}(\d{3})?", re.I)),
    ("TOEFL", re.compile(r"\bTOEFL\b(?:\s*iBT)?[^\d\n]{0,15}(\d{2,3})?", re.I)),
    ("JLPT", re.compile(r"\b(?:JLPT\s*)?(N[1-5])\b|\bJLPT\b", re.I)),
]
_PREFERENCE_HINT = re.compile(r"điểm cộng|ưu tiên|lợi thế|nice[- ]to[- ]have|preferred|\bplus\b", re.I)
# "có chứng chỉ AWS Cloud Practitioner là điểm cộng" → "AWS Cloud Practitioner" (tên bắt đầu bằng chữ hoa/số).
_CERT_GENERIC = re.compile(
    r"(?:chứng chỉ|certificate|certification)\s+(?:quốc tế\s+)?([A-Z0-9][\w+#./-]*(?:\s+[A-Z0-9][\w+#./-]*){0,5})"
)

_SALARY_CONTEXT = re.compile(r"lương|salary|thu nhập|compensation|income", re.I)
_SALARY_NEGOTIABLE = re.compile(r"thỏa thuận|thoả thuận|cạnh tranh|negotiable|competitive", re.I)
_MONEY = re.compile(
    r"(\$|usd|vnđ|vnd|đ)?\s*(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*"
    r"(triệu|tr\b|m\b|million|k\b|nghìn|ngàn|usd|vnđ|vnd|đ|\$)?",
    re.I,
)

_EDUCATION_LEVELS: list[tuple[str, re.Pattern[str]]] = [
    ("Tiến sĩ", re.compile(r"tiến sĩ|ph\.?d|doctorate", re.I)),
    ("Thạc sĩ", re.compile(r"thạc sĩ|master'?s?\b|mba\b", re.I)),
    ("Đại học", re.compile(r"đại học|cử nhân|kỹ sư|bachelor|university|undergraduate", re.I)),
    ("Cao đẳng", re.compile(r"cao đẳng|college|associate degree", re.I)),
    ("Trung cấp", re.compile(r"trung cấp|vocational", re.I)),
]

_LEVEL_PATTERNS: list[tuple[JobLevel, re.Pattern[str]]] = [
    (JobLevel.INTERN, re.compile(r"\b(intern(ship)?|thực tập( sinh)?|ojt|trainee)\b", re.I)),
    (JobLevel.MANAGER, re.compile(r"\b(manager|trưởng phòng|giám đốc|head of|director)\b", re.I)),
    (JobLevel.LEAD, re.compile(r"\b(lead|leader|trưởng nhóm|tech lead|principal)\b", re.I)),
    (JobLevel.SENIOR, re.compile(r"\b(senior|sr\.?|cao cấp)\b", re.I)),
    (JobLevel.JUNIOR, re.compile(r"\b(junior|jr\.?|fresher|entry[- ]level)\b", re.I)),
    (JobLevel.MID, re.compile(r"\b(middle|mid[- ]level|mid)\b", re.I)),
]

_EMPLOYMENT_PATTERNS: list[tuple[EmploymentType, re.Pattern[str]]] = [
    (EmploymentType.PART_TIME, re.compile(r"part[- ]time|bán thời gian", re.I)),
    (EmploymentType.CONTRACT, re.compile(r"\bcontract(or)?\b|hợp đồng (?:thời vụ|dự án|ngắn hạn)|freelance", re.I)),
    (EmploymentType.REMOTE, re.compile(r"\bfull[- ]?remote\b|làm việc từ xa|100% remote|\bremote\b", re.I)),
    (EmploymentType.FULL_TIME, re.compile(r"full[- ]time|toàn thời gian", re.I)),
]


@dataclass
class ParsedJD:
    title: str | None = None
    department: str | None = None
    location: str | None = None
    level: JobLevel | None = None
    employment_type: EmploymentType = EmploymentType.FULL_TIME
    experience_years_min: float | None = None
    experience_years_max: float | None = None
    min_salary: float | None = None
    max_salary: float | None = None
    currency: str = "VND"
    education_level: str | None = None
    mandatory_skills: list[str] = field(default_factory=list)
    preferred_skills: list[str] = field(default_factory=list)
    responsibilities: list[str] = field(default_factory=list)
    requirements: list[str] = field(default_factory=list)
    nice_to_have: list[str] = field(default_factory=list)
    benefits: list[str] = field(default_factory=list)  # Vòng 2 — không chấm điểm Vòng 1
    # --- Nhóm "Kinh nghiệm & Dự án" ---
    experience_field: str | None = None  # vd "Backend", "Kế toán tổng hợp"
    project_requirements: list[str] = field(default_factory=list)
    # --- Nhóm "Học vấn & Chứng chỉ" ---
    majors: list[str] = field(default_factory=list)
    min_gpa: float | None = None
    gpa_scale: float | None = None
    # {"name", "min_score", "is_mandatory", "evidence"}
    certificates: list[dict[str, Any]] = field(default_factory=list)
    # --- Nhóm "Lĩnh vực / Domain" (chỉ AI bóc) — {"name", "is_mandatory", "evidence"} ---
    domain_knowledge: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Chỉ có khi AI (LLM) bóc tách — xem src/services/jd_ai_parser.py
    summary: str | None = None
    domain: str | None = None
    skill_evidence: dict[str, str] = field(default_factory=dict)
    parser: str = RULE_BASED_PARSER
    ai_model: str | None = None

    def to_criteria(self) -> dict[str, Any]:
        """Dạng lưu vào JobDescription.parsed_criteria (JSONB) — giữ key cũ của seed data."""
        data = asdict(self)
        data["level"] = self.level.value if self.level else None
        data["employment_type"] = self.employment_type.value
        data["min_years_experience"] = self.experience_years_min or 0.0
        return data


def parse_jd_text(text: str, known_skills: Iterable[tuple[str, Iterable[str]]] | None = None) -> ParsedJD:
    text = normalize_text(text)
    if len(text) < MIN_JD_TEXT_LENGTH:
        raise JDParseError(
            "JD_TEXT_TOO_SHORT",
            f"Nội dung JD quá ngắn (tối thiểu {MIN_JD_TEXT_LENGTH} ký tự).",
        )
    if len(text) > MAX_JD_TEXT_LENGTH:
        raise JDParseError("JD_TEXT_TOO_LONG", f"Nội dung JD quá dài (tối đa {MAX_JD_TEXT_LENGTH:,} ký tự).")

    lines = [line for line in text.split("\n") if line.strip()]
    sections = _split_sections(lines)
    result = ParsedJD()

    for key, pattern in _FIELD_PATTERNS.items():
        for line in lines:
            match = pattern.match(_strip_bullet(line))
            if match:
                setattr(result, key, match.group(1).strip()[:255])
                break
    if not result.title:
        result.title = _guess_title(lines)

    result.responsibilities = sections.get("responsibilities", [])
    result.requirements = sections.get("requirements", [])
    result.nice_to_have = sections.get("nice_to_have", [])
    result.benefits = sections.get("benefits", [])

    _parse_experience(text, lines, result)
    _parse_salary(lines, result)
    result.education_level = _parse_education(sections.get("requirements") or lines)
    result.level = _parse_level(result.title or "", text, result.experience_years_min)
    result.employment_type = _parse_employment(text)
    _parse_skills(text, sections, result, known_skills)
    benefit_lines = set(sections.get("benefits", []))
    core_lines = [line for line in lines if _strip_bullet(line) not in benefit_lines]
    result.min_gpa, result.gpa_scale = parse_gpa_text("\n".join(core_lines))
    result.certificates = _parse_certificates(core_lines, set(sections.get("nice_to_have", [])))
    result.warnings = collect_warnings(result)
    return result


def collect_warnings(result: ParsedJD) -> list[str]:
    """Cảnh báo cho recruiter rà soát (HITL) — dùng chung cho rule-based và AI."""
    warnings: list[str] = []
    if not result.title:
        warnings.append("Không xác định được chức danh — sẽ dùng tên đợt tuyển dụng.")
    if result.experience_years_min is None:
        warnings.append("Không tìm thấy yêu cầu số năm kinh nghiệm.")
    if not result.mandatory_skills and not result.preferred_skills:
        warnings.append("Không nhận diện được kỹ năng nào trong JD.")
    if not result.requirements:
        warnings.append("Không tìm thấy mục 'Yêu cầu' — nên kiểm tra lại cấu trúc JD.")
    return warnings


def parse_experience_text(text: str) -> tuple[float | None, float | None]:
    """Số năm kinh nghiệm (min, max) từ 1 đoạn văn — regex xác định, dùng lại cho câu AI trích dẫn."""
    tmp = ParsedJD()
    lines = [line for line in normalize_text(text).split("\n") if line.strip()]
    # Câu do AI chọn đã đúng ngữ cảnh kinh nghiệm → không bắt buộc có chữ "kinh nghiệm"
    # (vd "ít nhất 3 năm làm kế toán tổng hợp").
    _parse_experience(text, lines, tmp, require_context=False)
    return tmp.experience_years_min, tmp.experience_years_max


def parse_gpa_text(text: str) -> tuple[float | None, float | None]:
    """GPA tối thiểu + thang điểm (4 hoặc 10). Thang không ghi → suy từ giá trị (≤ 4 → thang 4)."""
    for match in _GPA.finditer(normalize_text(text)):
        value = _to_number(match.group(1))
        scale = _to_number(match.group(2)) if match.group(2) else (4.0 if value <= 4 else 10.0)
        if scale in (4.0, 10.0, 100.0) and 0 < value <= scale:
            return value, scale
    return None, None


def parse_certificate_line(line: str, *, is_mandatory: bool = True, evidence: str | None = None) -> dict[str, Any] | None:
    """ "IELTS 6.5" → {"name": "IELTS", "min_score": 6.5, ...}; "AWS Solutions Architect" → min_score None."""
    clean = _strip_bullet(line).strip()
    if not clean:
        return None
    match = re.match(r"^(.*?)[\s:：≥>=]*(?:từ|tối thiểu)?\s*(\d+(?:[.,]\d+)?)\s*\+?\s*(?:trở lên|điểm)?$", clean, re.I)
    name, score = (match.group(1).strip(" -:"), _to_number(match.group(2))) if match else (clean, None)
    if not name:  # dòng chỉ có số
        return None
    return {"name": name[:100], "min_score": score, "is_mandatory": is_mandatory, "evidence": evidence}


def _parse_certificates(lines: list[str], nice_lines: set[str]) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for line in lines:
        clean = _strip_bullet(line)
        mandatory = clean not in nice_lines and not _PREFERENCE_HINT.search(clean)
        for match in _CERT_GENERIC.finditer(clean):
            label = re.split(r"\s+(?:là|được|hoặc|or|is)\b", match.group(1))[0].strip(" .,;")
            if len(label) >= 2 and label.casefold() not in {k.casefold() for k in found}:
                found[label] = {"name": label[:100], "min_score": None, "is_mandatory": mandatory, "evidence": clean[:300]}
        for name, pattern in _CERT_PATTERNS:
            match = pattern.search(clean)
            if not match:
                continue
            label, score = name, None
            if name == "JLPT":
                label = f"JLPT {match.group(1).upper()}" if match.group(1) else "JLPT"
            elif match.group(1):
                score = _to_number(match.group(1))
            # Mẫu chuẩn (có điểm) thắng mẫu chung "chứng chỉ X" nếu trùng tên.
            existing = next((k for k in found if k.casefold().startswith(label.casefold())), None)
            if existing and found[existing]["min_score"] is None and score is not None:
                del found[existing]
                existing = None
            if existing is None:
                found[label] = {"name": label, "min_score": score, "is_mandatory": mandatory, "evidence": clean[:300]}
    return list(found.values())


def parse_salary_text(text: str) -> tuple[float | None, float | None, str]:
    """Khoảng lương (min, max, tiền tệ) từ 1 đoạn văn — quy đổi "triệu"/"k" bằng code, không để LLM tính."""
    tmp = ParsedJD()
    _parse_salary([line for line in normalize_text(text).split("\n") if line.strip()], tmp)
    return tmp.min_salary, tmp.max_salary, tmp.currency


def _strip_bullet(line: str) -> str:
    return re.sub(r"^\s*(?:[-*•●▪◦+]|\d+[.)])\s*", "", line).strip()


def _split_sections(lines: list[str]) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines:
        clean = _strip_bullet(line)
        heading = _match_heading(clean)
        if heading:
            current = heading
            # "Yêu cầu: Python, SQL" — phần sau dấu ':' vẫn là nội dung.
            rest = re.split(r"[:：]", clean, maxsplit=1)
            if len(rest) == 2 and rest[1].strip():
                sections.setdefault(current, []).append(rest[1].strip())
            else:
                sections.setdefault(current, [])
            continue
        if current and clean:
            sections[current].append(clean)
    return sections


def _match_heading(line: str) -> str | None:
    # Heading thật thường ngắn; câu dài bắt đầu bằng "Kỹ năng..." là nội dung, không phải heading.
    head = re.split(r"[:：]", line, maxsplit=1)[0]
    if len(head) > 60:
        return None
    for name, pattern in _SECTION_PATTERNS:
        if pattern.match(head.strip()):
            return name
    return None


def _guess_title(lines: list[str]) -> str | None:
    for line in lines[:5]:
        clean = _strip_bullet(line)
        if 3 <= len(clean) <= 120 and not _match_heading(clean) and not clean.endswith((".", ":")):
            return clean
    return None


def _to_number(raw: str) -> float:
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
        return float(re.sub(r"[.,]", "", raw))
    return float(raw.replace(",", "."))


def _parse_experience(text: str, lines: list[str], result: ParsedJD, *, require_context: bool = True) -> None:
    candidates = [line for line in lines if not require_context or _EXP_CONTEXT.search(line)]
    for line in candidates:
        match = _EXP_YEAR_MONTH.search(line)
        if match:
            years = round(_to_number(match.group(1)) + _to_number(match.group(2)) / 12, 2)
            if 0 <= years <= 40:
                result.experience_years_min = years
                return
        match = _EXP_RANGE.search(line)
        if match:
            low, high = _to_number(match.group(1)), _to_number(match.group(2))
            if 0 <= low <= high <= 40:
                result.experience_years_min, result.experience_years_max = low, high
                return
        match = _EXP_SINGLE.search(line)
        if match:
            years = _to_number(match.group(1))
            if 0 <= years <= 40:
                result.experience_years_min = years
                return
        match = _EXP_MONTHS.search(line)
        # "lương tháng 13" không phải kinh nghiệm: chỉ nhận "N tháng" khi đứng trước chữ tháng.
        if match and not _SALARY_CONTEXT.search(line):
            months = _to_number(match.group(1))
            if 0 < months <= 120:
                result.experience_years_min = round(months / 12, 2)
                return
    if _NO_EXP.search(text):
        result.experience_years_min = 0.0


def _parse_salary(lines: list[str], result: ParsedJD) -> None:
    for line in lines:
        if not _SALARY_CONTEXT.search(line):
            continue
        if _SALARY_NEGOTIABLE.search(line) and not re.search(r"\d", line):
            return
        amounts: list[float] = []
        currency = "VND"
        for match in _MONEY.finditer(line):
            prefix, number, unit = match.group(1), match.group(2), (match.group(3) or "").lower()
            value = _to_number(number)
            if unit in ("triệu", "tr", "m", "million"):
                value *= 1_000_000
            elif unit in ("k", "nghìn", "ngàn"):
                value *= 1_000
            if (prefix or "").lower() in ("$", "usd") or unit in ("usd", "$"):
                currency = "USD"
            amounts.append(value)
        # Đơn vị "triệu" thường chỉ ghi ở số cuối: "15 - 20 triệu".
        # So với số THỨ HAI (không phải số cuối): "15 - 25 triệu, lương tháng 13" có số 13 ở cuối.
        if len(amounts) >= 2 and amounts[0] < 1_000 and amounts[1] >= 1_000_000:
            amounts[0] *= 1_000_000
        amounts = [a for a in amounts if a >= 100]  # loại số lẻ như "13" trong "lương tháng 13"
        if amounts:
            result.min_salary = min(amounts[:2])
            result.max_salary = max(amounts[:2]) if len(amounts) >= 2 else None
            result.currency = currency
            return


def _parse_education(lines: list[str]) -> str | None:
    joined = "\n".join(lines)
    # Lấy bậc thấp nhất được nêu — JD thường ghi "Đại học trở lên, ưu tiên Thạc sĩ".
    found = [label for label, pattern in _EDUCATION_LEVELS if pattern.search(joined)]
    return found[-1] if found else None


def _parse_level(title: str, text: str, years: float | None) -> JobLevel | None:
    for level, pattern in _LEVEL_PATTERNS:
        if pattern.search(title):
            return level
    # Ngoài chức danh chỉ tin tín hiệu thực tập — "lead the team" trong mô tả không có nghĩa là level Lead.
    if _LEVEL_PATTERNS[0][1].search(text):
        return JobLevel.INTERN
    if years is None:
        return None
    if years < 2:
        return JobLevel.JUNIOR
    if years < 5:
        return JobLevel.MID
    return JobLevel.SENIOR


def _parse_employment(text: str) -> EmploymentType:
    for employment, pattern in _EMPLOYMENT_PATTERNS:
        if pattern.search(text):
            return employment
    return EmploymentType.FULL_TIME


@lru_cache(maxsize=2048)
def _skill_regex(term: str) -> re.Pattern[str]:
    # \b không dùng được cho "C++", "C#", ".NET" → tự định nghĩa biên từ.
    return re.compile(rf"(?<![\w+#.]){re.escape(term)}(?![\w+#])", re.I)


def build_skill_vocabulary(
    db_skills: Iterable[tuple[str, Iterable[str]]] | None = None,
) -> list[tuple[str, list[str]]]:
    merged: dict[str, tuple[str, list[str]]] = {}
    for name, aliases in [*(db_skills or []), *DEFAULT_SKILL_VOCABULARY]:
        key = name.lower()
        if key in merged:
            merged[key][1].extend(a for a in aliases if a not in merged[key][1])
        else:
            merged[key] = (name, list(aliases))
    return list(merged.values())


def _parse_skills(
    text: str,
    sections: dict[str, list[str]],
    result: ParsedJD,
    known_skills: Iterable[tuple[str, Iterable[str]]] | None,
) -> None:
    vocab = build_skill_vocabulary(known_skills)
    nice_text = "\n".join(sections.get("nice_to_have", []))
    # Không quét mục quyền lợi: "được học Tiếng Anh miễn phí" không phải yêu cầu.
    benefit_lines = set(sections.get("benefits", []))
    core_text = "\n".join(
        _strip_bullet(line) for line in text.split("\n") if _strip_bullet(line) not in benefit_lines
    )
    for line in sections.get("nice_to_have", []):
        core_text = core_text.replace(line, "")

    for name, aliases in vocab:
        patterns = [_skill_regex(term) for term in [name, *aliases] if len(term) >= 2]
        if any(p.search(core_text) for p in patterns):
            result.mandatory_skills.append(name)
        elif any(p.search(nice_text) for p in patterns):
            result.preferred_skills.append(name)
