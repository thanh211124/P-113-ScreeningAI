"""Kiểm tra chứng chỉ / bằng cấp đính kèm CV — 100% Python xác định, KHÔNG gọi LLM.

Hai câu hỏi tách biệt:
1. Ownership — chứng chỉ có đúng của ứng viên không? Đối chiếu họ tên người được cấp, email, SĐT, ngày sinh
   in trên chứng chỉ với PII của CV chính. Chứng chỉ ghi tên người khác bị loại khỏi chấm điểm
   (và không được gửi cho LLM, tránh lộ PII của người thứ ba).
2. Validity — loại chứng chỉ, điểm, ngày cấp / hết hạn, mã chứng chỉ (đã che) và gợi ý nơi tra cứu.
   Hệ thống KHÔNG tự gọi dịch vụ bên ngoài để xác thực; recruiter tra cứu thủ công (HITL).

Kết quả lưu ở `resumes.parsed_data.certificate_checks` (khoá theo `fileHash`, không chứa PII) và
`screenings.flags.certificate_requirements` (đối chiếu yêu cầu chứng chỉ của JD) — không thêm bảng/cột.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.services.cv_parser import CandidatePII

# Trạng thái xác minh chủ sở hữu
STATUS_VERIFIED = "verified"  # tên / email / SĐT / ngày sinh trên chứng chỉ khớp CV
STATUS_UNCONFIRMED = "unconfirmed"  # đọc được nhưng không có thông tin định danh để đối chiếu, hoặc có mâu thuẫn nhẹ
STATUS_NAME_MISMATCH = "name_mismatch"  # chứng chỉ ghi tên người khác → loại khỏi chấm điểm
STATUS_UNREADABLE = "unreadable"  # ảnh scan / PDF không có chữ → chỉ ghép được theo tên file / thư mục

SCORING_STATUSES = frozenset({STATUS_VERIFIED, STATUS_UNCONFIRMED})

# Trạng thái đối chiếu yêu cầu chứng chỉ của JD
REQ_MET = "met"
REQ_NEEDS_REVIEW = "needs_review"
REQ_SCORE_BELOW = "score_below"
REQ_MENTIONED_ONLY = "mentioned_in_cv"
REQ_MISSING = "missing"

_ANONYMOUS_NAME = "Ứng viên ẩn danh"

# Thời hạn mặc định (năm) khi chứng chỉ KHÔNG ghi ngày hết hạn — dùng để ƯỚC TÍNH, luôn gắn cờ `expiry_inferred`.
# - IELTS / TOEIC / TOEFL: kết quả thường chỉ được chấp nhận 2 năm kể từ ngày thi.
# - AWS, Cisco (CCNA/CCNP), PMP: phải gia hạn sau 3 năm.
# Loại không có trong bảng (bằng cấp, JLPT...) coi như không hết hạn.
VALIDITY_YEARS: dict[str, int] = {"IELTS": 2, "TOEIC": 2, "TOEFL": 2, "AWS": 3, "CCNA": 3, "CCNP": 3, "PMP": 3}

# Tiền tố cảnh báo chứng chỉ trong `flags.anomalies` (bảng Shortlist dùng mã riêng `certificate_issue`)
CERT_ANOMALY_PREFIXES = ("Tệp đính kèm #", "Chứng chỉ trong CV")


def validity_years(cert_type: str | None) -> int | None:
    """'AWS Certified Solutions Architect' → 3; 'IELTS' → 2; 'JLPT N2' / 'Bằng cử nhân' → None (không hết hạn)."""
    if not cert_type:
        return None
    return VALIDITY_YEARS.get(cert_type.split(" ")[0].upper())


# -----------------------------------------------------------------------------
# Chuẩn hoá chuỗi
# -----------------------------------------------------------------------------


def fold_text(text: str) -> str:
    """Bỏ dấu tiếng Việt, chữ thường, gộp khoảng trắng."""
    replaced = unicodedata.normalize("NFC", text or "").replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip().lower()


def _name_tokens(name: str | None) -> list[str]:
    return [t for t in re.split(r"[^a-z]+", fold_text(name or "")) if t]


def _compact(name: str | None) -> str:
    return "".join(_name_tokens(name))


def names_match(a: str | None, b: str | None) -> bool:
    """So khớp họ tên bỏ dấu, không phụ thuộc thứ tự ("NGUYEN VAN AN" == "An Nguyen Van").

    Cho phép thiếu tên đệm ("Nguyen An" ~ "Nguyen Van An") khi trùng >= 2 từ.
    """
    la, lb = _name_tokens(a), _name_tokens(b)
    ta, tb = set(la), set(lb)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    # Thiếu tên đệm: tên ngắn hơn phải chứa cả từ ĐẦU và CUỐI của tên dài hơn
    # ("Nguyen An" ~ "Nguyen Van An", nhưng "Nguyen Van" KHÔNG khớp "Nguyen Van An").
    short, long_list = (ta, lb) if len(ta) <= len(tb) else (tb, la)
    if len(short) >= 2 and short <= set(long_list) and {long_list[0], long_list[-1]} <= short:
        return True
    return len(_compact(a)) >= 6 and _compact(a) == _compact(b)


def _name_in_text(name: str | None, folded_text: str) -> bool:
    """Họ tên CV (>= 2 từ) xuất hiện nguyên cụm trong văn bản chứng chỉ (xuôi hoặc đảo kiểu phương Tây)."""
    tokens = _name_tokens(name)
    if len(tokens) < 2:
        return False
    variants = {tuple(tokens), (tokens[-1], *tokens[:-1]), tuple(reversed(tokens))}
    for variant in variants:
        pattern = r"(?<![a-z])" + r"[\s,.\-_]+".join(re.escape(t) for t in variant) + r"(?![a-z])"
        if re.search(pattern, folded_text):
            return True
    return False


# -----------------------------------------------------------------------------
# Trích tên người được cấp
# -----------------------------------------------------------------------------

_HONORIFIC = r"(?i:(?:ông|bà|anh|chị|em|sinh\s+viên|học\s+viên|thí\s+sinh|mr|mrs|ms|miss|dr)\b\.?\s*[:：]?\s*)?"
_NAME_TAIL = r"(?P<name>[^\n\r]{2,80})"

_NAME_PATTERNS = [
    # Nhãn tường minh (chính xác nhất)
    re.compile(
        r"(?i:candidate(?:'s)?\s+name|full\s*name|name\s+of\s+(?:the\s+)?(?:holder|candidate|recipient|graduate)|"
        r"holder(?:'s)?\s+name|recipient(?:'s)?\s+name|"
        r"họ\s+và\s+tên(?:\s+(?:thí\s+sinh|học\s+viên|sinh\s+viên))?|họ\s+tên|"
        r"tên\s+(?:thí\s+sinh|học\s+viên|sinh\s+viên|người\s+(?:nhận|được\s+cấp)))"
        r"\s*[:：]\s*" + _HONORIFIC + _NAME_TAIL
    ),
    # Câu trao tặng ("This is to certify that ...", "awarded to ...", "Cấp cho ...")
    re.compile(
        r"(?i:this\s+is\s+to\s+certify\s+that|hereby\s+certif(?:y|ies)\s+that|certif(?:y|ies)\s+that|"
        r"is\s+(?:hereby\s+)?awarded\s+to|awarded\s+to|presented\s+to|granted\s+to|issued\s+to|conferred\s+(?:up)?on|"
        r"cấp\s+cho|trao\s+(?:tặng\s+)?cho|tặng\s+cho|"
        r"chứng\s+nhận(?=\s*(?:ông|bà|anh|chị|em|sinh\s+viên|học\s+viên|thí\s+sinh)))"
        r"\s*[:：\-]?\s*" + _HONORIFIC + _NAME_TAIL
    ),
]
_FAMILY_NAME_RE = re.compile(r"(?i:family\s*name|surname|last\s*name)\s*[:：]\s*(?P<name>[^\n\r]{1,60})")
_GIVEN_NAME_RE = re.compile(r"(?i:first\s*names?|given\s*names?)(?:\s*\(s\))?\s*[:：]\s*(?P<name>[^\n\r]{1,60})")

# Từ báo hiệu hết phần tên (so ở dạng bỏ dấu). Cố ý KHÔNG đưa các từ tiếng Việt trùng tên người
# (Nam, Thành, Khoa, Đỗ, Lã, Tài, Quân...) — nếu không sẽ cắt cụt họ tên và so khớp sai.
_NAME_STOP_WORDS = frozenset(
    {
        "for", "has", "have", "had", "who", "successfully", "the", "of", "on", "in", "with", "as", "and", "at",
        "date", "born", "birth", "dob", "email", "phone", "id", "no", "number", "score", "band", "first", "given",
        "family", "surname", "name", "names", "candidate", "sex", "gender", "nationality", "passport",
        "certificate", "certified", "course", "program", "programme", "level", "completed", "achieved",
        "ngay", "sinh", "gioi", "sdt", "dien", "thoai", "dia",
    }
)


def _clean_person_name(raw: str, *, min_tokens: int = 2) -> str | None:
    """Giữ các từ viết hoa đầu (Title Case / ALL CAPS) liên tiếp, dừng ở từ khoá hoặc từ viết thường."""
    kept: list[str] = []
    for token in re.split(r"\s+", raw.strip()):
        word = token.strip(".,;:()[]\"'“”")
        if not word:
            if kept:
                break
            continue
        core = word.replace("-", "").replace("'", "")
        if not core.isalpha() or not word[0].isupper() or fold_text(word) in _NAME_STOP_WORDS:
            break
        kept.append(word)
        if len(kept) >= 6:
            break
        if token != word and token.rstrip()[-1:] in ",;:":
            break
    if len(kept) < min_tokens:
        return None
    return " ".join(kept)


def extract_holder_name(text: str) -> str | None:
    """Tên người được cấp in trên chứng chỉ (None nếu không tìm thấy chắc chắn)."""
    if not text:
        return None
    normalized = unicodedata.normalize("NFC", text)
    for pattern in _NAME_PATTERNS:
        for match in pattern.finditer(normalized):
            name = _clean_person_name(match.group("name"))
            if name:
                return name
    family = _FAMILY_NAME_RE.search(normalized)
    given = _GIVEN_NAME_RE.search(normalized)
    if family and given:
        fam = _clean_person_name(family.group("name"), min_tokens=1)
        giv = _clean_person_name(given.group("name"), min_tokens=1)
        if fam and giv:
            return f"{fam} {giv}"
    return None


# -----------------------------------------------------------------------------
# Ngày tháng
# -----------------------------------------------------------------------------

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_ALT = "|".join(sorted(_MONTHS, key=len, reverse=True))

_DATE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"ngay\s*(\d{1,2})\s*thang\s*(\d{1,2})\s*nam\s*(\d{4})"), "dmy"),
    (re.compile(r"\b(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b"), "dmy"),
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s/\-]*({_MONTH_ALT})\.?[\s/\-,]*(\d{{4}})\b"), "d_mon_y"),
    (re.compile(rf"\b({_MONTH_ALT})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b"), "mon_d_y"),
    (re.compile(rf"\b({_MONTH_ALT})\.?[\s,/\-]+(\d{{4}})\b"), "mon_y"),
    (re.compile(r"\b(\d{1,2})[/.\-](\d{4})\b"), "my"),
]


def parse_date_loose(text: str) -> date | None:
    """Đọc ngày đầu tiên trong chuỗi: 12/03/2024, 2024-03-12, 12 March 2024, March 12, 2024, Mar 2024, 03/2024."""
    folded = fold_text(text)
    best: tuple[int, date] | None = None
    for pattern, kind in _DATE_PATTERNS:
        match = pattern.search(folded)
        if not match:
            continue
        g = match.groups()
        try:
            if kind == "dmy":
                value = date(int(g[2]), int(g[1]), int(g[0]))
            elif kind == "ymd":
                value = date(int(g[0]), int(g[1]), int(g[2]))
            elif kind == "d_mon_y":
                value = date(int(g[2]), _MONTHS[g[1]], int(g[0]))
            elif kind == "mon_d_y":
                value = date(int(g[2]), _MONTHS[g[0]], int(g[1]))
            elif kind == "mon_y":
                value = date(int(g[1]), _MONTHS[g[0]], 1)
            else:
                value = date(int(g[1]), int(g[0]), 1)
        except (ValueError, KeyError):
            continue
        if not 1950 <= value.year <= 2100:
            continue
        # Lấy ngày xuất hiện SỚM nhất trong chuỗi (gần nhãn nhất), không phải mẫu đầu tiên khớp
        if best is None or match.start() < best[0]:
            best = (match.start(), value)
    return best[1] if best else None


_ISSUE_LABEL_RE = re.compile(
    r"(?i:date\s+of\s+(?:issue|test|award|completion|examination|exam)|issue\s+date|issued\s+(?:on|date)|"
    r"test\s+date|exam(?:ination)?\s+date|awarded\s+on|completed\s+on|completion\s+date|"
    r"ngày\s+cấp|cấp\s+ngày|ngày\s+thi|ngày\s+dự\s+thi|ngày\s+hoàn\s+thành)"
)
_EXPIRY_LABEL_RE = re.compile(
    r"(?i:expir(?:y|ation|es)(?:\s+date|\s+on)?|valid\s+(?:until|through|thru|till|to)|"
    r"ngày\s+hết\s+hạn|hết\s+hạn(?:\s+ngày)?|có\s+giá\s+trị\s+(?:đến|tới)(?:\s+ngày)?|hiệu\s+lực\s+(?:đến|tới)(?:\s+ngày)?)"
)
_DOB_LABEL_RE = re.compile(
    r"(?i:date\s+of\s+birth|birth\s*date|d\.?o\.?b\.?|ngày\s+sinh|sinh\s+ngày|ngày,?\s*tháng,?\s*năm\s+sinh)"
)


def _date_after_label(text: str, label_re: re.Pattern[str]) -> date | None:
    for match in label_re.finditer(text):
        found = parse_date_loose(text[match.end() : match.end() + 60])
        if found:
            return found
    return None


def _add_years(value: date, years: int) -> date:
    try:
        return value.replace(year=value.year + years)
    except ValueError:  # 29/02
        return value.replace(year=value.year + years, day=28)


# -----------------------------------------------------------------------------
# Loại chứng chỉ, điểm, mã chứng chỉ
# -----------------------------------------------------------------------------

_CERT_TYPES: list[tuple[str, re.Pattern[str]]] = [
    ("IELTS", re.compile(r"\bIELTS\b", re.I)),
    ("TOEIC", re.compile(r"\bTOEIC\b", re.I)),
    ("TOEFL", re.compile(r"\bTOEFL\b", re.I)),
    ("VSTEP", re.compile(r"\bVSTEP\b", re.I)),
    ("HSK", re.compile(r"\bHSK\b")),
    ("TOPIK", re.compile(r"\bTOPIK\b", re.I)),
    ("PMP", re.compile(r"\bPMP\b|Project\s+Management\s+Professional", re.I)),
    ("CFA", re.compile(r"\bCFA\b")),
    ("ACCA", re.compile(r"\bACCA\b")),
    ("CPA", re.compile(r"\bCPA\b")),
    ("CCNA", re.compile(r"\bCCNA\b")),
    ("CCNP", re.compile(r"\bCCNP\b")),
    ("Scrum", re.compile(r"\b(?:PSM|CSM|PSPO|Scrum\s+Master|Scrum\s+Product\s+Owner)\b", re.I)),
    ("ISTQB", re.compile(r"\bISTQB\b", re.I)),
]
_JLPT_RE = re.compile(r"\bJLPT\b(?:[^\n]{0,30}?\b(N[1-5])\b)?|\b(N[1-5])\b[^\n]{0,20}\bJLPT\b", re.I)
_AWS_RE = re.compile(r"AWS\s+Certified(?:\s*[-–:]?\s*((?:[A-Z][\w\-]*)(?:\s+[A-Z][\w\-]*){0,4}))?")
_GCP_RE = re.compile(r"Google\s+Cloud\s+Certified(?:\s*[-–:]?\s*((?:[A-Z][\w\-]*)(?:\s+[A-Z][\w\-]*){0,4}))?")
_MS_RE = re.compile(r"Microsoft\s+Certified(?:\s*[-–:]?\s*((?:[A-Z][\w\-]*)(?:\s+[A-Z][\w\-]*){0,4}))?")
_DEGREE_TYPES: list[tuple[str, re.Pattern[str]]] = [
    ("Bằng tiến sĩ", re.compile(r"tiến\s+sĩ|doctor\s+of\s+philosophy|\bph\.?d\b", re.I)),
    ("Bằng thạc sĩ", re.compile(r"thạc\s+sĩ|master\s+of\b", re.I)),
    ("Bằng kỹ sư", re.compile(r"bằng\s+kỹ\s+sư|degree\s+of\s+engineer", re.I)),
    ("Bằng cử nhân", re.compile(r"cử\s+nhân|bachelor\s+of\b", re.I)),
    ("Bảng điểm", re.compile(r"bảng\s+điểm|academic\s+transcript|\btranscript\b", re.I)),
    ("Bằng tốt nghiệp", re.compile(r"bằng\s+tốt\s+nghiệp|diploma", re.I)),
]

_SCORE_PATTERNS: dict[str, tuple[list[re.Pattern[str]], float, float]] = {
    "IELTS": (
        [
            re.compile(r"(?i:overall\s+band\s+score|overall\s+band|overall\s+score|overall)\s*[:：]?\s*(\d(?:[.,][05])?)(?!\d)"),
            re.compile(r"(?i:band\s+score|band)\s*[:：]?\s*(\d(?:[.,][05])?)(?!\d)"),
            # Dòng CV tự khai: "IELTS 7.0", "IELTS Academic: 6.5" (không ăn nhầm năm "IELTS (2021)")
            re.compile(r"(?i:IELTS)(?:\s+(?i:academic|general(?:\s+training)?))?\s*[:：\-–]?\s*(\d(?:[.,][05])?)(?!\d)"),
        ],
        1.0,
        9.0,
    ),
    "TOEIC": (
        [
            re.compile(r"(?i:total\s+score|tổng\s+điểm|total)\s*[:：]?\s*(\d{2,3})(?!\d)"),
            re.compile(r"(?i:TOEIC)\D{0,25}?(\d{3})(?!\d)"),
            re.compile(r"(?i:score|điểm)\s*[:：]?\s*(\d{2,3})(?!\d)"),
        ],
        10.0,
        990.0,
    ),
    "TOEFL": (
        [
            re.compile(r"(?i:total\s+score|total)\s*[:：]?\s*(\d{2,3})(?!\d)"),
            re.compile(r"(?i:TOEFL(?:\s+iBT)?)\D{0,25}?(\d{2,3})(?!\d)"),
        ],
        0.0,
        120.0,
    ),
}

_CREDENTIAL_ID_RE = re.compile(
    r"(?i:credential\s*(?:id|number)|certificate\s*(?:no\.?|number|id|code)|certification\s*(?:no\.?|number|id)|"
    r"validation\s*(?:number|code|no\.?)|verification\s*(?:code|number|id|no\.?)|"
    r"test\s+report\s+form\s*(?:no\.?|number)?|\bTRF\s*(?:no\.?|number)?|registration\s*(?:no\.?|number)|"
    r"license\s*(?:no\.?|number)|số\s+hiệu(?:\s+văn\s+bằng)?|số\s+vào\s+sổ(?:\s+cấp\s+bằng)?|"
    r"số\s+chứng\s+chỉ|mã\s+(?:chứng\s+chỉ|xác\s+minh|tra\s+cứu))"
    r"\s*[:：#.]?\s*(?P<id>[A-Za-z0-9][A-Za-z0-9\-/.]{3,39})"
)
_VERIFY_URL_RE = re.compile(
    r"(?i)\b(?:https?://)?(?:www\.)?(credly\.com|credential\.net|accredible\.com|coursera\.org/(?:verify|account/accomplishments)|"
    r"udemy\.com/certificate|learn\.microsoft\.com|cp\.certmetrics\.com|verify\.[a-z0-9.\-]+)\S*"
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){8,10}(?!\d)")

_VERIFY_HINTS = {
    "IELTS": "Đối chiếu số Test Report Form (TRF) với đơn vị tổ chức thi (IDP / British Council) qua kênh tra cứu dành cho tổ chức.",
    "TOEIC": "Tra cứu điểm theo mã/số báo danh với IIG Việt Nam hoặc ETS.",
    "TOEFL": "Yêu cầu ứng viên gửi điểm chính thức qua ETS hoặc đối chiếu bản PDF của ETS.",
    "AWS": "Tra cứu Validation Number tại trang AWS Certification Validation (aws.amazon.com/verification).",
    "Google Cloud": "Tra cứu huy hiệu/Credential ID trên trang chứng chỉ Google Cloud (thường qua Credly / Accredible).",
    "Microsoft": "Kiểm tra trên hồ sơ Microsoft Learn (transcript chia sẻ) của ứng viên.",
    "PMP": "Tra cứu trong PMI Certification Registry.",
    "Bằng": "Tra cứu văn bằng trên cổng tra cứu của trường cấp bằng (theo số hiệu / số vào sổ).",
}


def detect_certificate_type(text: str) -> str | None:
    if not text:
        return None
    jlpt = _JLPT_RE.search(text)
    if jlpt:
        level = (jlpt.group(1) or jlpt.group(2) or "").upper()
        return f"JLPT {level}".strip()
    for pattern, prefix in ((_AWS_RE, "AWS Certified"), (_GCP_RE, "Google Cloud Certified"), (_MS_RE, "Microsoft Certified")):
        match = pattern.search(text)
        if match:
            suffix = (match.group(1) or "").strip()
            return f"{prefix} {suffix}".strip()[:100]
    for label, pattern in _CERT_TYPES:
        if pattern.search(text):
            return label
    for label, pattern in _DEGREE_TYPES:
        if pattern.search(text):
            return label
    return None


def extract_score(text: str, cert_type: str | None) -> float | None:
    """Điểm chứng chỉ bằng regex (không để LLM đọc số). Chỉ hỗ trợ loại có thang điểm rõ ràng."""
    if not text or not cert_type:
        return None
    spec = _SCORE_PATTERNS.get(cert_type.split()[0].upper())
    if not spec:
        return None
    patterns, low, high = spec
    for pattern in patterns:
        for match in pattern.finditer(text):
            try:
                value = float(match.group(1).replace(",", "."))
            except ValueError:
                continue
            if low <= value <= high:
                return value
    return None


def mask_credential_id(value: str | None) -> str | None:
    """Chỉ giữ 4 ký tự cuối: mã chứng chỉ có thể dùng để tra ngược ra họ tên (Blind Mode)."""
    if not value:
        return None
    clean = value.strip().rstrip(".")
    return ("•" * min(8, max(0, len(clean) - 4))) + clean[-4:]


def _extract_credential_id(text: str) -> str | None:
    for match in _CREDENTIAL_ID_RE.finditer(text):
        candidate = match.group("id").strip().rstrip(".")
        if any(ch.isdigit() for ch in candidate):
            return candidate
    return None


def _verify_hint(cert_type: str | None) -> str | None:
    if not cert_type:
        return None
    for key, hint in _VERIFY_HINTS.items():
        if cert_type.startswith(key):
            return hint
    return None


def _normalize_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("84") and len(digits) >= 10:
        digits = "0" + digits[2:]
    return digits


# -----------------------------------------------------------------------------
# Kết quả kiểm tra 1 chứng chỉ
# -----------------------------------------------------------------------------


@dataclass
class CertificateCheck:
    file_hash: str
    index: int  # thứ tự tệp đính kèm (1-based) — dùng trong cảnh báo thay cho tên file (tên file có thể chứa PII)
    status: str
    match_method: str = "folder"
    reasons: list[str] = field(default_factory=list)
    identifiers_matched: list[str] = field(default_factory=list)  # name | email | phone | dob
    holder_name_found: bool = False
    cert_type: str | None = None
    score: float | None = None
    issue_date: str | None = None
    expiry_date: str | None = None
    expiry_inferred: bool = False
    is_expired: bool = False
    credential_id_masked: str | None = None
    has_verification_link: bool = False
    verify_hint: str | None = None
    # Văn bản đã ẩn danh, bỏ dấu — chỉ dùng trong RAM để đối chiếu yêu cầu JD, KHÔNG serialize
    searchable_text: str = field(default="", repr=False)

    @property
    def used_for_scoring(self) -> bool:
        return self.status in SCORING_STATUSES

    def to_dict(self) -> dict[str, Any]:
        return {
            "fileHash": self.file_hash,
            "index": self.index,
            "status": self.status,
            "matchMethod": self.match_method,
            "reasons": list(self.reasons),
            "identifiersMatched": list(self.identifiers_matched),
            "holderNameFound": self.holder_name_found,
            "certType": self.cert_type,
            "score": self.score,
            "issueDate": self.issue_date,
            "expiryDate": self.expiry_date,
            "expiryInferred": self.expiry_inferred,
            "isExpired": self.is_expired,
            "credentialIdMasked": self.credential_id_masked,
            "hasVerificationLink": self.has_verification_link,
            "verifyHint": self.verify_hint,
            "usedForScoring": self.used_for_scoring,
        }


def is_readable_text(text: str | None) -> bool:
    """Văn bản placeholder của `_extract_attachment_text_safe` (bắt đầu bằng '[') coi như không đọc được."""
    clean = (text or "").strip()
    return len(clean) >= 15 and not clean.startswith("[")


def verify_certificate(
    raw_text: str,
    *,
    pii: CandidatePII,
    file_hash: str,
    index: int,
    match_method: str = "folder",
    reference_date: datetime | date | None = None,
) -> CertificateCheck:
    """Kiểm tra 1 chứng chỉ (văn bản GỐC chưa ẩn danh) so với PII của CV chính."""
    ref = reference_date or datetime.now(UTC)
    ref_date = ref.date() if isinstance(ref, datetime) else ref

    check = CertificateCheck(file_hash=file_hash, index=index, status=STATUS_UNCONFIRMED, match_method=match_method)
    if not is_readable_text(raw_text):
        check.status = STATUS_UNREADABLE
        check.reasons.append(
            "Không đọc được chữ trên tệp (ảnh scan / PDF không có lớp văn bản); hệ thống chỉ ghép theo "
            f"{_describe_match_method(match_method)} — cần mở file gốc kiểm tra họ tên."
        )
        return check

    text = unicodedata.normalize("NFC", raw_text)
    folded = fold_text(text)

    # --- Thông tin chứng chỉ ---
    check.cert_type = detect_certificate_type(text)
    check.score = extract_score(text, check.cert_type)
    issue = _date_after_label(text, _ISSUE_LABEL_RE)
    expiry = _date_after_label(text, _EXPIRY_LABEL_RE)
    if issue:
        check.issue_date = issue.isoformat()
    years = validity_years(check.cert_type)
    if expiry is None and issue and years:
        expiry = _add_years(issue, years)
        check.expiry_inferred = True
    if expiry:
        check.expiry_date = expiry.isoformat()
        check.is_expired = expiry < ref_date
        if check.is_expired:
            note = (
                f"đã quá {years} năm kể từ ngày cấp/ngày thi (ước tính)"
                if check.expiry_inferred
                else "đã hết hạn theo ngày ghi trên chứng chỉ"
            )
            check.reasons.append(f"Chứng chỉ {note} (hạn {expiry.strftime('%d/%m/%Y')}).")
    check.credential_id_masked = mask_credential_id(_extract_credential_id(text))
    check.has_verification_link = bool(_VERIFY_URL_RE.search(text))
    check.verify_hint = _verify_hint(check.cert_type)
    if check.has_verification_link:
        check.verify_hint = "Chứng chỉ có link xác thực trực tuyến — mở file gốc để truy cập link."

    # --- Đối chiếu chủ sở hữu ---
    cv_name = pii.full_name if pii.full_name and pii.full_name != _ANONYMOUS_NAME else None
    cv_email = (pii.email or "").lower()
    if cv_email.endswith("@anonymous.local"):
        cv_email = ""
    cv_phone = _normalize_phone(pii.phone or "")

    cert_emails = {e.lower() for e in _EMAIL_RE.findall(text)}
    cert_phones = {_normalize_phone(p) for p in _PHONE_RE.findall(text)}
    if cv_email and cv_email in cert_emails:
        check.identifiers_matched.append("email")
    if cv_phone and len(cv_phone) >= 9 and cv_phone in cert_phones:
        check.identifiers_matched.append("phone")

    dob_conflict = False
    cert_dob = _date_after_label(text, _DOB_LABEL_RE)
    cv_dob = parse_date_loose(pii.date_of_birth_raw) if pii.date_of_birth_raw else None
    if cert_dob and cv_dob:
        if cert_dob == cv_dob:
            check.identifiers_matched.append("dob")
        else:
            dob_conflict = True

    holder = extract_holder_name(text)
    check.holder_name_found = holder is not None
    holder_matches = bool(holder and cv_name and names_match(holder, cv_name))
    name_present = bool(cv_name and _name_in_text(cv_name, folded))
    if holder_matches or name_present:
        check.identifiers_matched.insert(0, "name")

    strong_ids = [i for i in check.identifiers_matched if i in ("email", "phone")]
    if holder and cv_name and not holder_matches and not name_present:
        if strong_ids:
            check.status = STATUS_UNCONFIRMED
            check.reasons.append(
                "Họ tên in trên chứng chỉ khác họ tên trong CV, nhưng email/SĐT lại trùng — cần recruiter xác minh."
            )
        else:
            check.status = STATUS_NAME_MISMATCH
            check.reasons.append(
                "Họ tên người được cấp trên chứng chỉ KHÔNG khớp họ tên trong CV — đã loại khỏi chấm điểm."
            )
    elif dob_conflict:
        check.status = STATUS_UNCONFIRMED
        check.reasons.append("Ngày sinh trên chứng chỉ khác ngày sinh trong CV — cần xác minh.")
    elif check.identifiers_matched:
        check.status = STATUS_VERIFIED
    elif holder and not cv_name:
        check.status = STATUS_UNCONFIRMED
        check.reasons.append("CV không có họ tên để đối chiếu với tên trên chứng chỉ.")
    else:
        check.status = STATUS_UNCONFIRMED
        check.reasons.append(
            "Chứng chỉ không ghi họ tên/email/SĐT/ngày sinh đọc được để đối chiếu — "
            f"đang tin theo {_describe_match_method(match_method)}."
        )
    return check


def _describe_match_method(method: str) -> str:
    return {
        "folder": "thư mục chứa file",
        "pii_email": "email",
        "pii_phone": "số điện thoại",
        "pii_name": "họ tên",
        "filename_name": "tên file",
    }.get(method, method)


def build_anomalies(checks: list[CertificateCheck]) -> list[str]:
    """Cảnh báo ngắn cho `flags.anomalies` — không chứa tên file / họ tên (tránh lộ PII trong Blind Mode)."""
    out: list[str] = []
    for c in checks:
        label = f"Tệp đính kèm #{c.index}" + (f" ({c.cert_type})" if c.cert_type else "")
        if c.status == STATUS_NAME_MISMATCH:
            out.append(f"{label}: chứng chỉ ghi tên người khác ứng viên — đã loại khỏi chấm điểm.")
        elif c.status == STATUS_UNREADABLE:
            out.append(f"{label}: không đọc được nội dung để xác minh chủ sở hữu chứng chỉ.")
        if c.is_expired:
            out.append(f"{label}: chứng chỉ đã hết hạn ({_fmt_iso(c.expiry_date)}).")
    return out


def _fmt_iso(value: str | None) -> str:
    if not value:
        return "?"
    try:
        return date.fromisoformat(value).strftime("%d/%m/%Y")
    except ValueError:
        return value


# -----------------------------------------------------------------------------
# Link chứng chỉ (Credly, Coursera...) trong CV
# -----------------------------------------------------------------------------
# URL thường chứa họ tên (credly.com/users/nguyen-van-an) → che TRƯỚC khi gửi LLM. URL đầy đủ chỉ nằm trong
# văn bản gốc (resumes.ocr_raw_text / vault) và chỉ trả cho recruiter sau Shortlist qua endpoint có audit log.
# Hệ thống KHÔNG tự truy cập link (tránh SSRF, vi phạm điều khoản nền tảng, lộ việc đang xét hồ sơ).

KNOWN_CERT_PLATFORMS: dict[str, str] = {
    "credly.com": "Credly",
    "youracclaim.com": "Credly (Acclaim)",
    "accredible.com": "Accredible",
    "credential.net": "Accredible",
    "coursera.org": "Coursera",
    "udemy.com": "Udemy",
    "learn.microsoft.com": "Microsoft Learn",
    "cp.certmetrics.com": "CertMetrics",
    "edx.org": "edX",
    "freecodecamp.org": "freeCodeCamp",
    "hackerrank.com": "HackerRank",
    "datacamp.com": "DataCamp",
    "badgr.com": "Badgr",
}
_SKIP_HOSTS = ("linkedin.com", "github.com")  # đã có bộ che riêng [LINKEDIN] / [GITHUB] trong cv_parser
_URL_CHARS = r"[^\s<>\"'\[\]()]"
_KNOWN_HOST_ALT = "|".join(re.escape(h) for h in sorted(KNOWN_CERT_PLATFORMS, key=len, reverse=True))
URL_RE = re.compile(
    rf"(?:https?://|www\.){_URL_CHARS}+"
    rf"|(?<![\w@./\-])(?:[a-z0-9\-]+\.)*(?:{_KNOWN_HOST_ALT})(?:/{_URL_CHARS}*)?",
    re.I,
)
_CERT_PATH_HINT_RE = re.compile(r"cert|badge|verif|credential|chung-?chi|chungchi|diploma|transcript", re.I)
_URL_TRAILING = ".,;:!?…"
EMBEDDED_LINKS_HEADER = "[EMBEDDED CERTIFICATE LINKS]"


@dataclass
class CertificateLink:
    index: int
    url: str = field(repr=False)  # PII — KHÔNG serialize
    host: str | None = None  # chỉ điền khi thuộc nền tảng đã biết (host lạ có thể chính là tên người)
    platform: str | None = None
    is_suspicious: bool = False
    imitates: str | None = None  # tên nền tảng mà link giả dạng
    source: str = "text"  # text | pdf_link | docx_link
    context: str = ""  # dòng CV đã ẩn danh chứa link / chữ gắn link
    cert_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "host": self.host,
            "platform": self.platform,
            "isKnownPlatform": self.platform is not None,
            "isSuspicious": self.is_suspicious,
            "imitates": self.imitates,
            "source": self.source,
            "context": self.context[:200],
            "certType": self.cert_type,
        }


def _clean_url(url: str) -> str:
    return url.rstrip(_URL_TRAILING)


def _split_url(url: str) -> tuple[str, str]:
    from urllib.parse import urlsplit

    full = url if re.match(r"(?i)https?://", url) else "http://" + url
    try:
        parts = urlsplit(full)
        host = (parts.hostname or "").lower()
    except ValueError:
        return "", ""
    host = host[4:] if host.startswith("www.") else host
    rest = (parts.path or "") + (f"?{parts.query}" if parts.query else "")
    return host, rest


def _host_in(host: str, domain: str) -> bool:
    """So khớp ĐÚNG tên miền: 'credly.com' / 'www.credly.com' hợp lệ; 'credly.com.evil.xyz' thì không."""
    return host == domain or host.endswith("." + domain)


def classify_url(url: str) -> dict[str, Any]:
    """kind = skip (để bộ che khác xử lý / giữ nguyên) | other (URL thường) | cert (link chứng chỉ)."""
    host, rest = _split_url(url)
    if not host or any(_host_in(host, h) for h in _SKIP_HOSTS):
        return {"kind": "skip"}
    for domain, name in KNOWN_CERT_PLATFORMS.items():
        if _host_in(host, domain):
            if not rest.strip("/"):
                return {"kind": "skip"}  # chỉ nhắc tên trang ("học trên coursera.org"), không phải link xác thực
            return {"kind": "cert", "host": domain, "platform": name, "suspicious": False, "imitates": None}
    imitates = next(
        (name for domain, name in KNOWN_CERT_PLATFORMS.items() if len(domain.split(".")[0]) >= 5 and domain.split(".")[0] in host),
        None,
    )
    if imitates or _CERT_PATH_HINT_RE.search(host + rest):
        return {"kind": "cert", "host": None, "platform": None, "suspicious": bool(imitates), "imitates": imitates}
    return {"kind": "other"}


def mask_urls(text: str, *, numbered: bool = True) -> str:
    """Thay link chứng chỉ bằng `[CERT_LINK #n: credly.com]`, URL khác bằng `[LINK]` (giữ LinkedIn/GitHub cho bộ che riêng).

    Đánh số theo thứ tự xuất hiện — trùng với `find_text_links()` trên cùng văn bản.
    """
    counter = 0

    def _replace(match: re.Match[str]) -> str:
        nonlocal counter
        raw = match.group(0)
        url = _clean_url(raw)
        tail = raw[len(url) :]
        info = classify_url(url)
        if info["kind"] == "skip":
            return raw
        if info["kind"] == "other":
            return "[LINK]" + tail
        counter += 1
        label = f" #{counter}" if numbered else ""
        return f"[CERT_LINK{label}: {info['host'] or 'nền tảng chưa xác định'}]" + tail

    return URL_RE.sub(_replace, text)


def find_text_links(text: str, *, source: str = "text") -> list[CertificateLink]:
    """Link chứng chỉ trong văn bản GỐC (chứa URL đầy đủ), đánh số giống `mask_urls`."""
    links: list[CertificateLink] = []
    for match in URL_RE.finditer(text or ""):
        url = _clean_url(match.group(0))
        info = classify_url(url)
        if info["kind"] != "cert":
            continue
        links.append(
            CertificateLink(
                index=len(links) + 1,
                url=url,
                host=info["host"],
                platform=info["platform"],
                is_suspicious=info["suspicious"],
                imitates=info["imitates"],
                source=source,
            )
        )
    return links


def collect_certificate_links(raw_text: str) -> list[CertificateLink]:
    """Đọc lại toàn bộ link chứng chỉ (kể cả link gắn trong PDF/DOCX đã lưu ở khối cuối văn bản gốc).

    Dùng ở endpoint mở link sau Shortlist — thứ tự trùng với lúc parse CV.
    """
    body, _, embedded = (raw_text or "").partition(EMBEDDED_LINKS_HEADER)
    links = find_text_links(body)
    for extra in find_text_links(embedded, source="embedded"):
        extra.index = len(links) + 1
        links.append(extra)
    return links


def attach_link_context(links: list[CertificateLink], anonymized_text: str) -> None:
    """Gắn dòng CV đã ẩn danh chứa token `[CERT_LINK #n...]` làm ngữ cảnh + đoán loại chứng chỉ từ dòng đó."""
    lines = (anonymized_text or "").split("\n")
    for link in links:
        token = f"[CERT_LINK #{link.index}:"
        for idx, line in enumerate(lines):
            if token in line:
                context = line.strip()
                # Dòng chỉ có link ("Credly: [CERT_LINK #1...]") → lấy thêm dòng phía trên làm ngữ cảnh
                if len(URL_TOKEN_RE.sub("", context).strip(" :-–•|")) < 8 and idx > 0:
                    context = f"{lines[idx - 1].strip()} {context}"
                link.context = context[:200]
                break
        link.cert_type = link.cert_type or detect_certificate_type(link.context)


URL_TOKEN_RE = re.compile(r"\[(?:CERT_LINK[^\]]*|LINK)\]")


# -----------------------------------------------------------------------------
# Chứng chỉ ghi trong thân CV (tự khai, không có tệp đính kèm)
# -----------------------------------------------------------------------------

_YEAR_RE = re.compile(r"(?<!\d)(19[89]\d|20\d{2})(?!\d)")
# Tách khoảng "03/2023 - 03/2026", "2023–2026", "2023 đến 2026" — KHÔNG tách gạch nối trong ngày "12-03-2024"
_DATE_SPLIT_RE = re.compile(r"\s[-–—]\s|\s(?:to|đến|tới)\s|(?<=\d)[–—](?=\d)", re.I)
_DEGREE_LABELS = frozenset(label for label, _ in _DEGREE_TYPES)


@dataclass
class CvCertificateMention:
    index: int
    cert_type: str
    line: str  # dòng CV đã ẩn danh
    score: float | None = None
    issue_date: str | None = None
    date_precision: str | None = None  # day | month | year
    expiry_date: str | None = None
    expiry_inferred: bool = False
    is_expired: bool = False
    has_link: bool = False
    superseded: bool = False  # đã có bản mới hơn cùng loại trong CV

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "certType": self.cert_type,
            "line": self.line[:200],
            "score": self.score,
            "issueDate": self.issue_date,
            "datePrecision": self.date_precision,
            "expiryDate": self.expiry_date,
            "expiryInferred": self.expiry_inferred,
            "isExpired": self.is_expired,
            "hasLink": self.has_link,
            "superseded": self.superseded,
        }


def _dates_in_line(line: str) -> list[tuple[date, str]]:
    """Mọi mốc ngày trong 1 dòng (kể cả khoảng "03/2023 - 03/2026").

    Không rõ ngày → lấy cuối kỳ cho có lợi cho ứng viên: "03/2022" → 31/03/2022, "2021" → 31/12/2021.
    """
    import calendar

    found: list[tuple[date, str]] = []
    for part in _DATE_SPLIT_RE.split(URL_TOKEN_RE.sub(" ", line)):
        value = parse_date_loose(part)
        if value:
            has_day = re.search(r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}|\d{4}[/.\-]\d{1,2}[/.\-]\d{1,2}|ngay\s*\d", fold_text(part))
            has_day = has_day or re.search(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_ALT})\b|\b(?:{_MONTH_ALT})\.?\s+\d{{1,2}},", fold_text(part))
            if has_day:
                found.append((value, "day"))
            else:
                last_day = calendar.monthrange(value.year, value.month)[1]
                found.append((value.replace(day=last_day), "month"))
            continue
        years = [int(y) for y in _YEAR_RE.findall(part)]
        if years:
            found.append((date(max(years), 12, 31), "year"))
    return found


def _same_type(a: str | None, b: str | None) -> bool:
    fa, fb = fold_text(a or ""), fold_text(b or "")
    return bool(fa and fb) and (fa == fb or fa.startswith(fb) or fb.startswith(fa))


def extract_cv_certificate_mentions(
    anonymized_text: str,
    *,
    reference_date: datetime | date | None = None,
) -> list[CvCertificateMention]:
    """Dòng CV nhắc chứng chỉ có thời hạn/điểm (IELTS 7.0 – 03/2022, AWS SAA 2021...). Bỏ qua bằng cấp."""
    ref = reference_date or datetime.now(UTC)
    ref_date = ref.date() if isinstance(ref, datetime) else ref
    body = (anonymized_text or "").split("[ATTACHMENTS & CERTIFICATES]")[0]
    mentions: list[CvCertificateMention] = []
    seen: set[tuple[str, str]] = set()
    for raw_line in body.split("\n"):
        line = raw_line.strip()
        if not line or len(line) > 400:
            continue
        cert_type = detect_certificate_type(line)
        if not cert_type or cert_type in _DEGREE_LABELS or (cert_type, line) in seen:
            continue
        seen.add((cert_type, line))
        mention = CvCertificateMention(
            index=len(mentions) + 1,
            cert_type=cert_type,
            line=line[:200],
            score=extract_score(line, cert_type),
            has_link="[CERT_LINK" in line,
        )
        explicit_expiry = _date_after_label(line, _EXPIRY_LABEL_RE)
        dates = _dates_in_line(line)
        expiry: date | None = None
        if dates:
            issue, precision = min(dates, key=lambda d: d[0])
            mention.issue_date, mention.date_precision = issue.isoformat(), precision
            if explicit_expiry:
                expiry = explicit_expiry
            elif len(dates) >= 2:
                expiry = max(d for d, _ in dates)  # khoảng hiệu lực "03/2023 - 03/2026"
            else:
                years = validity_years(cert_type)
                if years:
                    expiry, mention.expiry_inferred = _add_years(issue, years), True
        elif explicit_expiry:
            expiry = explicit_expiry
        if expiry:
            mention.expiry_date = expiry.isoformat()
            mention.is_expired = expiry < ref_date
        mentions.append(mention)

    # Có nhiều bản cùng loại (AWS SAA 2020 và 2024) → chỉ xét bản mới nhất
    for m in mentions:
        if m.issue_date and any(
            o is not m and _same_type(o.cert_type, m.cert_type) and o.issue_date and o.issue_date > m.issue_date
            for o in mentions
        ):
            m.superseded = True
    return mentions


def build_cv_certificate_anomalies(
    mentions: list[CvCertificateMention],
    links: list[CertificateLink],
    checks: list[CertificateCheck] | None = None,
) -> list[str]:
    """Cảnh báo cho chứng chỉ trong thân CV — đi vào `flags.anomalies` và câu hỏi phỏng vấn `document_clarification`."""
    checks = checks or []
    out: list[str] = []
    for m in mentions:
        if m.superseded:
            continue
        valid_attachment = any(
            c.used_for_scoring and not c.is_expired and _same_type(c.cert_type, m.cert_type) for c in checks
        )
        if m.is_expired and not valid_attachment:
            how = "ước tính đã hết hạn" if m.expiry_inferred else "đã hết hạn"
            out.append(
                f"Chứng chỉ trong CV ({m.cert_type}): {how} từ {_fmt_iso(m.expiry_date)} — "
                "cần hỏi lại trình độ / chứng chỉ hiện tại."
            )
        if m.score is not None:
            for c in checks:
                if c.status == STATUS_VERIFIED and c.score is not None and _same_type(c.cert_type, m.cert_type):
                    if abs(c.score - m.score) > 1e-9:
                        out.append(
                            f"Chứng chỉ trong CV ({m.cert_type}): CV ghi điểm {m.score:g} nhưng tệp đính kèm "
                            f"#{c.index} ghi {c.score:g}."
                        )
                    break
    for link in links:
        if link.is_suspicious:
            target = f"giả dạng {link.imitates}" if link.imitates else "không thuộc nền tảng chứng chỉ đã biết"
            out.append(f"Chứng chỉ trong CV: link xác thực #{link.index} {target} — kiểm tra kỹ trước khi tin.")
    return out


# -----------------------------------------------------------------------------
# Đối chiếu yêu cầu chứng chỉ của JD
# -----------------------------------------------------------------------------

_GENERIC_CERT_WORDS = frozenset(
    {
        "chung", "chi", "certificate", "certification", "certified", "cert", "bang", "cap", "co", "tro", "len",
        "toi", "thieu", "diem", "hoac", "or", "and", "va", "the", "of", "level", "trinh", "do", "tuong", "duong",
        "equivalent", "above", "plus",
    }
)


def _significant_tokens(name: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", fold_text(name)) if len(t) >= 2 and t not in _GENERIC_CERT_WORDS]


def _contains_tokens(tokens: list[str], folded: str) -> bool:
    return bool(tokens) and all(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", folded) for t in tokens)


def _requirement_matches(req_name: str, check: CertificateCheck) -> bool:
    tokens = _significant_tokens(req_name)
    if not tokens:
        return False
    cert_type_folded = fold_text(check.cert_type or "")
    if cert_type_folded and _contains_tokens(tokens, cert_type_folded):
        return True
    return _contains_tokens(tokens, check.searchable_text)


_ALT_SPLIT_RE = re.compile(r"\b(?:hoặc|hoac|or)\b|/", re.I)


def _alternative_groups(jd_certs: list[dict[str, Any]]) -> dict[int, int]:
    """Chứng chỉ thay thế ("IELTS 6.5 hoặc TOEIC 750") — cùng câu căn cứ có 'hoặc/or' → cùng 1 nhóm, chỉ cần đạt 1."""
    by_evidence: dict[str, list[int]] = {}
    for idx, cert in enumerate(jd_certs):
        evidence = str(cert.get("evidence") or "").strip()
        if evidence and _ALT_SPLIT_RE.search(evidence):
            by_evidence.setdefault(evidence, []).append(idx)
    groups: dict[int, int] = {}
    group_id = 0
    for members in by_evidence.values():
        if len(members) >= 2:
            group_id += 1
            for idx in members:
                groups[idx] = group_id
    return groups


def _text_matches(req_name: str, cert_type: str | None, text: str) -> bool:
    tokens = _significant_tokens(req_name)
    if not tokens:
        return False
    return _contains_tokens(tokens, fold_text(cert_type or "")) or _contains_tokens(tokens, fold_text(text))


def evaluate_certificate_requirements(
    jd_certs: list[dict[str, Any]] | None,
    checks: list[CertificateCheck],
    cv_text: str = "",
    *,
    mentions: list[CvCertificateMention] | None = None,
    links: list[CertificateLink] | None = None,
) -> dict[str, Any]:
    """So yêu cầu chứng chỉ của JD với bằng chứng của ứng viên. Thông tin để recruiter xem xét — KHÔNG phải hard gate.

    Thứ tự tin cậy: tệp đính kèm đã xác minh > link xác thực trong CV > dòng CV tự khai.
    `accept_expired` (do recruiter bật trên từng chứng chỉ của JD) cho phép tính chứng chỉ đã quá hạn.
    """
    certs = [c for c in (jd_certs or []) if isinstance(c, dict) and str(c.get("name") or "").strip()]
    groups = _alternative_groups(certs)
    cv_folded = fold_text(cv_text)
    mentions = [m for m in (mentions or []) if not m.superseded]
    links = list(links or [])
    items: list[dict[str, Any]] = []

    for idx, req in enumerate(certs):
        name = str(req["name"]).strip()
        accept_expired = bool(req.get("accept_expired", False))
        min_score = req.get("min_score")
        try:
            min_score_f = float(min_score) if min_score is not None else None
        except (TypeError, ValueError):
            min_score_f = None
        matching = [c for c in checks if _requirement_matches(name, c)]
        usable = [c for c in matching if c.used_for_scoring]
        foreign = [c for c in matching if c.status == STATUS_NAME_MISMATCH]

        status = REQ_MISSING
        note = "Không có chứng chỉ đính kèm phù hợp."
        matched_index: int | None = None
        evidence = "none"
        best_rank = -1
        rank = {REQ_MET: 3, REQ_NEEDS_REVIEW: 2, REQ_SCORE_BELOW: 1}
        for c in usable:
            if c.is_expired and not accept_expired:
                st, nt = REQ_NEEDS_REVIEW, "Có chứng chỉ phù hợp nhưng đã hết hạn (JD không chấp nhận chứng chỉ quá hạn)."
            elif c.status != STATUS_VERIFIED:
                st, nt = REQ_NEEDS_REVIEW, "Có chứng chỉ phù hợp nhưng chưa xác minh được chủ sở hữu."
            elif min_score_f is not None and c.score is None:
                st, nt = REQ_NEEDS_REVIEW, f"Không đọc được điểm trên chứng chỉ để so với yêu cầu {min_score_f:g}."
            elif min_score_f is not None and c.score is not None and c.score < min_score_f:
                st, nt = REQ_SCORE_BELOW, f"Điểm {c.score:g} thấp hơn yêu cầu {min_score_f:g}."
            else:
                st = REQ_MET
                nt = f"Đạt (điểm {c.score:g})." if c.score is not None else "Đạt — chứng chỉ đã xác minh chủ sở hữu."
                if c.is_expired:
                    nt = nt.rstrip(".") + " — đã hết hạn nhưng JD chấp nhận."
            if rank[st] > best_rank:
                best_rank, status, note, matched_index, evidence = rank[st], st, nt, c.index, "attachment"

        if status == REQ_MISSING:
            req_links = [lk for lk in links if _text_matches(name, lk.cert_type, lk.context)]
            req_mentions = [m for m in mentions if _text_matches(name, m.cert_type, m.line)]
            if foreign:
                note = "Chứng chỉ đính kèm cùng loại ghi tên người khác — không được tính."
            elif req_links:
                link = sorted(req_links, key=lambda lk: lk.is_suspicious)[0]
                status, evidence = REQ_NEEDS_REVIEW, "link"
                note = (
                    f"CV có link xác thực #{link.index} ({link.platform}) — mở link để kiểm tra (sau Shortlist)."
                    if not link.is_suspicious
                    else f"CV có link #{link.index} nhưng không thuộc nền tảng chứng chỉ đã biết — nghi vấn, kiểm tra kỹ."
                )
            elif req_mentions:
                m = max(req_mentions, key=lambda x: x.issue_date or "")
                evidence = "cv_mention"
                score_note = f", điểm {m.score:g}" if m.score is not None else ""
                if m.is_expired and not accept_expired:
                    status = REQ_NEEDS_REVIEW
                    how = "ước tính đã hết hạn" if m.expiry_inferred else "đã hết hạn"
                    note = f"CV tự khai{score_note} — {how} từ {_fmt_iso(m.expiry_date)}; không có tệp đính kèm."
                elif min_score_f is not None and m.score is not None and m.score < min_score_f:
                    status = REQ_SCORE_BELOW
                    note = f"Theo CV tự khai: điểm {m.score:g} thấp hơn yêu cầu {min_score_f:g}."
                else:
                    status = REQ_MENTIONED_ONLY
                    note = f"CV có nhắc (tự khai{score_note}) nhưng không đính kèm chứng chỉ để kiểm chứng."
            elif _contains_tokens(_significant_tokens(name), cv_folded):
                status, evidence = REQ_MENTIONED_ONLY, "cv_mention"
                note = "CV có nhắc tới nhưng không đính kèm chứng chỉ để kiểm chứng."

        items.append(
            {
                "name": name,
                "minScore": min_score_f,
                "isMandatory": bool(req.get("is_mandatory", True)),
                "acceptExpired": accept_expired,
                "alternativeGroup": groups.get(idx),
                "status": status,
                "attachmentIndex": matched_index,
                "evidence": evidence,
                "note": note,
            }
        )

    satisfied_groups = {it["alternativeGroup"] for it in items if it["alternativeGroup"] and it["status"] == REQ_MET}
    mandatory_unmet = [
        it["name"]
        for it in items
        if it["isMandatory"]
        and it["status"] != REQ_MET
        and not (it["alternativeGroup"] and it["alternativeGroup"] in satisfied_groups)
    ]
    return {"items": items, "mandatoryUnmet": mandatory_unmet}


def has_certificate_issue(
    checks: list[dict[str, Any]] | None,
    requirements: dict[str, Any] | None,
    links: list[dict[str, Any]] | None = None,
) -> bool:
    """Cờ cảnh báo cho bảng Shortlist: chứng chỉ sai tên / hết hạn / link nghi vấn / thiếu chứng chỉ bắt buộc."""
    for c in checks or []:
        if isinstance(c, dict) and (c.get("status") in (STATUS_NAME_MISMATCH, STATUS_UNREADABLE) or c.get("isExpired")):
            return True
    if any(isinstance(lk, dict) and lk.get("isSuspicious") for lk in links or []):
        return True
    return bool((requirements or {}).get("mandatoryUnmet"))
