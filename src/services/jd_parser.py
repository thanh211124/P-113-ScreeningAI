"""JD parser — đọc JD (PDF / DOCX / Text) và trích tiêu chí sàng lọc. UC-02.

Vì sao rule-based, không gọi LLM:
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
from typing import Any
from xml.etree import ElementTree

from src.models.campaign import JDSourceType
from src.models.job import EmploymentType, JobLevel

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


def detect_source_type(filename: str | None, content: bytes) -> JDSourceType:
    """Nhận diện định dạng bằng magic bytes (không tin đuôi file / content-type từ client)."""
    name = (filename or "").lower()
    if content.startswith(b"%PDF"):
        return JDSourceType.PDF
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
    raise JDParseError("UNSUPPORTED_JD_FORMAT", "Chỉ hỗ trợ JD dạng PDF, DOCX hoặc Text (.txt, .md).")


def _is_docx_zip(content: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            return "word/document.xml" in zf.namelist()
    except zipfile.BadZipFile:
        return False


def extract_text(content: bytes, source_type: JDSourceType) -> str:
    if not content:
        raise JDParseError("EMPTY_JD_FILE", "File JD rỗng.")
    if source_type == JDSourceType.PDF:
        text = _extract_pdf(content)
    elif source_type == JDSourceType.DOCX:
        text = _extract_docx(content)
    else:
        text = _decode_text(content)
    return normalize_text(text)


def _extract_pdf(content: bytes) -> str:
    import fitz  # pymupdf — import muộn để module dùng được khi chỉ parse text

    try:
        with fitz.open(stream=content, filetype="pdf") as doc:
            if doc.needs_pass:
                raise JDParseError("ENCRYPTED_JD_FILE", "File PDF có mật khẩu, không đọc được.")
            pages = [page.get_text("text", sort=True) for page in doc]
    except JDParseError:
        raise
    except Exception as exc:  # pymupdf ném nhiều loại lỗi khác nhau cho file hỏng
        raise JDParseError("CORRUPTED_JD_FILE", "File PDF bị hỏng hoặc không đọc được.") from exc

    text = "\n".join(pages)
    if len(text.strip()) < MIN_JD_TEXT_LENGTH:
        raise JDParseError(
            "JD_NO_TEXT_LAYER",
            "PDF không có lớp văn bản (có thể là bản scan). Vui lòng tải file PDF xuất từ Word hoặc dán nội dung JD.",
        )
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
    benefits: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_criteria(self) -> dict[str, Any]:
        """Dạng lưu vào JobDescription.parsed_criteria (JSONB) — giữ key cũ của seed data."""
        data = asdict(self)
        data["level"] = self.level.value if self.level else None
        data["employment_type"] = self.employment_type.value
        data["min_years_experience"] = self.experience_years_min or 0.0
        data["parser"] = "rule_based_v1"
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

    if not result.title:
        result.warnings.append("Không xác định được chức danh — sẽ dùng tên đợt tuyển dụng.")
    if result.experience_years_min is None:
        result.warnings.append("Không tìm thấy yêu cầu số năm kinh nghiệm.")
    if not result.mandatory_skills and not result.preferred_skills:
        result.warnings.append("Không nhận diện được kỹ năng nào trong từ điển kỹ năng chuẩn.")
    if not result.requirements:
        result.warnings.append("Không tìm thấy mục 'Yêu cầu' — nên kiểm tra lại cấu trúc JD.")
    return result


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


def _parse_experience(text: str, lines: list[str], result: ParsedJD) -> None:
    candidates = [line for line in lines if _EXP_CONTEXT.search(line)]
    for line in candidates:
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
        if len(amounts) >= 2 and amounts[0] < 1_000 <= amounts[-1] and amounts[-1] >= 1_000_000:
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
