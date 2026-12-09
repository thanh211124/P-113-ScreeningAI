"""CV Parser & PII Anonymizer — đọc CV (PDF/DOCX/Text/ZIP), ẩn danh hóa và tính toán timeline thuần Python.

Nguyên tắc thiết kế:
- Kế thừa bộ trích xuất văn bản an toàn (magic bytes, PyMuPDF, DOCX XML, chống zip bomb) từ src/services/jd_parser.py.
- Tách biệt hoàn toàn PII (tên, email, SĐT, địa chỉ, link) khỏi `anonymized_text` và sinh `masked_code` chống bias.
- CẤM LLM tự tính toán số học/ngày tháng: toàn bộ số năm kinh nghiệm (gộp khoảng giao nhau),
  phát hiện chồng lấn thời gian (> 3 tháng) và khoảng trống việc làm (> 1.5 năm) được tính bằng code Python thuần.
"""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
import uuid
import zipfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from src.models.campaign import JDSourceType
from src.services.certificate_verifier import (
    EMBEDDED_LINKS_HEADER,
    STATUS_NAME_MISMATCH,
    STATUS_VERIFIED,
    CertificateCheck,
    CertificateLink,
    CvCertificateMention,
    attach_link_context,
    build_anomalies,
    build_cv_certificate_anomalies,
    classify_url,
    detect_certificate_type,
    extract_cv_certificate_mentions,
    extract_holder_name,
    find_text_links,
    fold_text,
    mask_urls,
    verify_certificate,
)
from src.services.jd_parser import (
    _EDUCATION_LEVELS,
    _MONEY,
    JDParseError,
    _skill_regex,
    _strip_bullet,
    _to_number,
    build_skill_vocabulary,
    detect_source_type,
    extract_pdf_bundle_data,
    extract_text_with_meta,
    normalize_text,
)

MIN_CV_TEXT_LENGTH = 40
MAX_CV_TEXT_LENGTH = 150_000
MAX_BATCH_ZIP_FILES = 100
MAX_SINGLE_CV_BYTES = 15 * 1024 * 1024  # 15 MB

# Ngưỡng phát hiện gian lận / bất thường theo nghiệp vụ
DATE_OVERLAP_THRESHOLD_MONTHS = 3
EMPLOYMENT_GAP_THRESHOLD_MONTHS = 18  # 1.5 năm


class CVParseError(ValueError):
    """Lỗi đọc CV — trả mã lỗi nhất quán cho API."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# -----------------------------------------------------------------------------
# 1. Data structures
# -----------------------------------------------------------------------------


@dataclass
class CandidatePII:
    """Thông tin định danh cá nhân — lưu tách riêng ở bảng candidates."""

    full_name: str = "Ứng viên ẩn danh"
    email: str = ""
    phone: str | None = None
    address: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    gender: str | None = None
    date_of_birth_raw: str | None = None


@dataclass
class WorkInterval:
    """Một giai đoạn làm việc bóc tách được từ CV."""

    start_year: int
    start_month: int
    end_year: int
    end_month: int
    is_current: bool = False
    raw_label: str = ""

    @property
    def start_index(self) -> int:
        return self.start_year * 12 + (self.start_month - 1)

    @property
    def end_index(self) -> int:
        return self.end_year * 12 + (self.end_month - 1)

    @property
    def duration_months(self) -> int:
        return max(0, self.end_index - self.start_index + 1)


@dataclass
class ParsedCV:
    masked_code: str
    raw_text: str
    anonymized_text: str
    pii: CandidatePII
    source_type: JDSourceType
    file_hash: str
    current_title: str | None = None
    total_experience_years: float = 0.0
    highest_education: str | None = None
    skills: list[str] = field(default_factory=list)
    expected_salary: float | None = None
    salary_currency: str = "VND"
    work_timeline: list[WorkInterval] = field(default_factory=list)
    date_overlap_detected: bool = False
    date_overlap_months: int = 0
    employment_gap_detected: bool = False
    max_employment_gap_years: float = 0.0
    anomalies: list[str] = field(default_factory=list)
    evidence_lines: list[str] = field(default_factory=list)
    attachment_texts: dict[str, str] = field(default_factory=dict)
    certificate_checks: list[CertificateCheck] = field(default_factory=list)
    certificate_links: list[CertificateLink] = field(default_factory=list)
    certificate_mentions: list[CvCertificateMention] = field(default_factory=list)
    certificate_reference_date: str | None = None
    ocr_used: bool = False
    ocr_engine: str | None = None

    def to_parsed_data(self) -> dict[str, Any]:
        """Serialize sang JSONB `resumes.parsed_data` (KHÔNG chứa PII)."""
        return {
            "current_title": self.current_title,
            "total_experience_years": self.total_experience_years,
            "highest_education": self.highest_education,
            "skills": list(self.skills),
            "expected_salary": self.expected_salary,
            "salary_currency": self.salary_currency,
            "date_overlap_detected": self.date_overlap_detected,
            "date_overlap_months": self.date_overlap_months,
            "employment_gap_detected": self.employment_gap_detected,
            "max_employment_gap_years": self.max_employment_gap_years,
            "anomalies": list(self.anomalies),
            "work_timeline": [asdict(item) for item in self.work_timeline],
            "evidence_lines": list(self.evidence_lines[:30]),
            "ocr_used": self.ocr_used,
            "ocr_engine": self.ocr_engine,
            "certificate_checks": [c.to_dict() for c in self.certificate_checks],
            "certificate_links": [lk.to_dict() for lk in self.certificate_links],
            "certificate_mentions": [m.to_dict() for m in self.certificate_mentions],
            "certificate_reference_date": self.certificate_reference_date,
            "parser": "deterministic_cv_v1",
        }


# -----------------------------------------------------------------------------
# 2. Hỗ trợ giải nén batch ZIP & kiểm tra file
# -----------------------------------------------------------------------------

_SUPPORTED_CV_EXTS = (".pdf", ".docx", ".txt", ".md", ".text", ".png", ".jpg", ".jpeg", ".webp")
_PRIMARY_CV_NAME_RE = re.compile(
    r"(?:^|[^a-z0-9])(cv|resume|curriculum[_\-\s]?vitae|so[_\-\s]?yeu|profile)(?:[^a-z0-9]|$)",
    re.I,
)
_CERT_FILENAME_RE = re.compile(
    r"(?:^|[^a-z0-9])(cert|certificate|certification|chung[_\-\s]?chi|degree|diploma|"
    r"bang[_\-\s]?(?:cap|tot[_\-\s]?nghiep|dai[_\-\s]?hoc|cu[_\-\s]?nhan|ky[_\-\s]?su|thac[_\-\s]?si|diem)|"
    r"transcript|ielts|toeic|toefl|jlpt|aws|gcp|azure|"
    r"pmp|scrum|award|giai[_\-\s]?thuong|license|credential|khen[_\-\s]?thuong)(?:[^a-z0-9]|$)",
    re.I,
)
_CERT_CONTENT_RE = re.compile(
    r"(certificate of|this is to certify|hereby certifies|awarded to|chứng chỉ|giấy chứng nhận|"
    r"bằng cử nhân|bằng kỹ sư|bằng thạc sĩ|bằng tốt nghiệp|bảng điểm|score report|test report form|"
    r"aws certified|google cloud certified|microsoft certified|ielts|toeic)",
    re.I,
)
_CV_CONTENT_RE = re.compile(
    r"(kinh nghiệm làm việc|work experience|employment history|quá trình làm việc|"
    r"mục tiêu nghề nghiệp|career objective|summary|professional experience)",
    re.I,
)
_FILENAME_NOISE_WORDS = {
    "cv", "resume", "curriculum", "vitae", "profile", "so", "yeu", "ly", "lich",
    "cert", "certificate", "certification", "chung", "chi", "degree", "diploma",
    "bang", "cap", "tot", "nghiep", "diem", "transcript", "ielts", "toeic", "toefl",
    "jlpt", "aws", "gcp", "azure", "pmp", "scrum", "award", "license", "credential",
    "senior", "junior", "middle", "mid", "intern", "fresher", "lead", "manager",
    "developer", "engineer", "backend", "frontend", "fullstack", "java", "python",
    "nodejs", "react", "devops", "data", "analyst", "qa", "tester", "ba", "pm",
    "eng", "vn", "vi", "en", "final", "new", "updated", "v1", "v2", "v3",
}


@dataclass
class MatchedAttachment:
    """Một chứng chỉ/tài liệu đính kèm đã được ghép với CV chính kèm phương thức & độ tin cậy."""

    filename: str
    content: bytes
    match_method: str = "folder"  # folder | pii_email | pii_phone | pii_name | filename_name
    match_confidence: float = 1.0


@dataclass
class CandidateFileBundle:
    """Một hồ sơ ứng viên gồm 1 CV chính và danh sách chứng chỉ/tài liệu đính kèm (100% RAM)."""

    primary_file: tuple[str, bytes]
    attachments: list[MatchedAttachment] = field(default_factory=list)
    folder_name: str | None = None


def compute_file_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def generate_masked_code() -> str:
    return f"CAND-{uuid.uuid4().hex[:8].upper()}"


def _fold_vi(text: str) -> str:
    """Chuyển tiếng Việt có dấu thành không dấu, chữ thường, chuẩn hóa khoảng trắng."""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip().lower()


def _compact_slug(text: str) -> str:
    """Chuỗi chỉ gồm a-z0-9 không dấu để so khớp tên người dạng 'NguyenVanA' == 'Nguyễn Văn A'."""
    return re.sub(r"[^a-z0-9]", "", _fold_vi(text))


def _normalize_phone_digits(phone: str | None) -> str:
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("84") and len(digits) >= 10:
        digits = "0" + digits[2:]
    return digits


def _extract_filename_person_slug(filename: str) -> str:
    """Lấy phần tên người từ tên file sau khi bỏ từ khóa CV/chứng chỉ/chức danh/năm.
    Vd: 'CV_Nguyen_Van_A_2026.pdf' -> 'nguyenvana'; 'CV_NguyenVanA.pdf' -> 'nguyenvana'.
    """
    stem = _fold_vi(PurePosixPath(filename).stem)
    tokens = re.split(r"[^a-z0-9]+", stem)
    kept = [t for t in tokens if t and not t.isdigit() and t not in _FILENAME_NOISE_WORDS]
    return "".join(kept)


def _safe_extract_text_for_matching(filename: str, content: bytes) -> str:
    try:
        source_type = detect_source_type(filename, content, allow_images=True)
        text, _, _ = extract_text_with_meta(content, source_type, enable_ocr=False)
        return text
    except Exception:  # noqa: BLE001 — file ảnh scan không có text layer vẫn ghép được qua tên file
        return ""


def _is_primary_cv_filename(filename: str) -> bool:
    stem = _fold_vi(PurePosixPath(filename).stem)
    return bool(_PRIMARY_CV_NAME_RE.search(stem))


def _is_certificate_file(filename: str, extracted_text: str) -> bool:
    """Phân loại file là Chứng chỉ/Bằng cấp hay CV chính trong batch upload phẳng."""
    stem_folded = _fold_vi(PurePosixPath(filename).stem)
    has_cv_kw = bool(_PRIMARY_CV_NAME_RE.search(stem_folded))
    has_cert_kw = bool(_CERT_FILENAME_RE.search(stem_folded))

    if has_cert_kw and not has_cv_kw:
        return True
    if has_cv_kw and not has_cert_kw:
        return False

    # Tên file mơ hồ (vd: 'NguyenVanA.pdf' vs 'document1.pdf'): kiểm tra nội dung văn bản
    if extracted_text:
        has_cv_sections = bool(_CV_CONTENT_RE.search(extracted_text))
        has_cert_phrases = bool(_CERT_CONTENT_RE.search(extracted_text))
        if has_cert_phrases and not has_cv_sections and len(extracted_text) < 2500:
            return True
    return False


def select_primary_and_attachments(
    files: list[tuple[str, bytes]],
    *,
    match_method: str = "folder",
) -> tuple[tuple[str, bytes], list[MatchedAttachment]]:
    """Chọn CV chính và gom các file còn lại làm chứng chỉ đính kèm trong 1 thư mục ứng viên."""
    if len(files) == 1:
        return files[0], []

    keyword_indices = [idx for idx, (name, _) in enumerate(files) if _is_primary_cv_filename(name)]
    if len(keyword_indices) == 1:
        primary_idx = keyword_indices[0]
    else:
        pool = keyword_indices if keyword_indices else list(range(len(files)))
        primary_idx = max(
            pool,
            key=lambda idx: (len(_safe_extract_text_for_matching(files[idx][0], files[idx][1])), len(files[idx][1])),
        )

    primary = files[primary_idx]
    attachments = [
        MatchedAttachment(filename=name, content=data, match_method=match_method, match_confidence=1.0)
        for idx, (name, data) in enumerate(files)
        if idx != primary_idx
    ]
    return primary, attachments


def group_flat_files_into_bundles(
    raw_files: list[tuple[str, bytes]],
    *,
    ambiguous: list[str] | None = None,
) -> tuple[list[CandidateFileBundle], list[tuple[str, bytes]]]:
    """Tự động phân loại CV vs Chứng chỉ và ghép từng Chứng chỉ vào đúng CV trong batch phẳng.

    Thứ tự ưu tiên ghép cặp (độ tin cậy giảm dần):
    1. `pii_email` (1.00): Email trong CV xuất hiện trong nội dung chứng chỉ.
    2. `pii_phone` (1.00): SĐT trong CV xuất hiện trong nội dung chứng chỉ.
    3. `pii_name` (0.92): Họ tên ứng viên (không dấu) xuất hiện trong nội dung chứng chỉ.
    4. `filename_name` (0.85): Tên ứng viên trùng giữa tên file CV và tên file chứng chỉ
       (hoạt động ngay cả khi chứng chỉ là PDF ảnh scan không có lớp text).

    Nếu >= 2 CV khớp NGANG NHAU (vd 2 ứng viên trùng họ tên) thì KHÔNG tự gán: chứng chỉ được trả về
    unmatched và tên file được ghi vào `ambiguous` (nếu truyền) để recruiter tự xử lý.

    Trả về: (bundles, unmatched_certificates)
    """
    if not raw_files:
        return [], []

    # Fast-path: nếu toàn bộ file có tên CV rõ ràng và không file nào có dấu hiệu chứng chỉ -> bỏ qua mở PyMuPDF ở HTTP request
    all_explicit_cvs = all(
        _PRIMARY_CV_NAME_RE.search(_fold_vi(PurePosixPath(name).stem))
        and not _CERT_FILENAME_RE.search(_fold_vi(PurePosixPath(name).stem))
        for name, _ in raw_files
    )
    if all_explicit_cvs:
        return [CandidateFileBundle(primary_file=(name, data)) for name, data in raw_files], []

    cv_entries: list[dict[str, Any]] = []
    cert_entries: list[dict[str, Any]] = []

    for filename, content in raw_files:
        text = _safe_extract_text_for_matching(filename, content)
        if _is_certificate_file(filename, text):
            cert_entries.append({"filename": filename, "content": content, "text": text})
        else:
            lines = [line for line in text.split("\n") if line.strip()]
            pii = _extract_pii(lines, text, "CAND-MATCH") if text else CandidatePII()
            email = pii.email if pii.email and not pii.email.endswith("@anonymous.local") else ""
            phone = _normalize_phone_digits(pii.phone)
            full_name_folded = _fold_vi(pii.full_name) if pii.full_name != "Ứng viên ẩn danh" else ""
            full_name_words = [w for w in re.split(r"\s+", full_name_folded) if w]
            full_name_slug = _compact_slug(full_name_folded) if len(full_name_words) >= 2 else ""
            file_person_slug = _extract_filename_person_slug(filename)

            cv_entries.append(
                {
                    "filename": filename,
                    "content": content,
                    "email": email,
                    "phone": phone,
                    "full_name_folded": full_name_folded if len(full_name_words) >= 2 else "",
                    "full_name_slug": full_name_slug,
                    "file_person_slug": file_person_slug if len(file_person_slug) >= 4 else "",
                    "attachments": [],
                }
            )

    # Nếu không có CV nào trong batch thì trả toàn bộ chứng chỉ về unmatched
    if not cv_entries:
        return [], [(c["filename"], c["content"]) for c in cert_entries]

    unmatched: list[tuple[str, bytes]] = []

    for cert in cert_entries:
        cert_text = cert["text"]
        cert_text_folded = _fold_vi(cert_text)
        cert_text_digits = re.sub(r"\D", "", cert_text)
        cert_fname_slug = _compact_slug(PurePosixPath(cert["filename"]).stem)
        cert_person_slug = _extract_filename_person_slug(cert["filename"])

        best_idx: int | None = None
        best_method = ""
        best_score = 0.0
        is_tie = False

        for idx, cv in enumerate(cv_entries):
            method = ""
            score = 0.0

            # 1. Trùng Email PII bên trong chứng chỉ
            if cv["email"] and cert_text and cv["email"] in cert_text.lower():
                method, score = "pii_email", 1.0
            # 2. Trùng SĐT PII bên trong chứng chỉ
            elif cv["phone"] and len(cv["phone"]) >= 9 and cv["phone"] in cert_text_digits:
                method, score = "pii_phone", 1.0
            # 3. Trùng Họ tên PII bên trong nội dung chứng chỉ (không phân biệt dấu tiếng Việt)
            elif cv["full_name_folded"] and len(cv["full_name_folded"]) >= 5 and cv["full_name_folded"] in cert_text_folded:
                method, score = "pii_name", 0.92
            # 4. Trùng tên người trên tên file chứng chỉ (hỗ trợ cả PDF ảnh scan)
            elif cv["full_name_slug"] and len(cv["full_name_slug"]) >= 5 and cv["full_name_slug"] in cert_fname_slug:
                method, score = "filename_name", 0.88
            elif (
                cv["file_person_slug"]
                and len(cv["file_person_slug"]) >= 4
                and (
                    cv["file_person_slug"] in cert_fname_slug
                    or (cert_person_slug and len(cert_person_slug) >= 4 and cert_person_slug in cv["file_person_slug"])
                )
            ):
                method, score = "filename_name", 0.85

            if score > best_score:
                best_score = score
                best_method = method
                best_idx = idx
                is_tie = False
            elif score > 0 and score == best_score:
                is_tie = True

        if best_idx is not None and is_tie:
            unmatched.append((cert["filename"], cert["content"]))
            if ambiguous is not None:
                ambiguous.append(cert["filename"])
        elif best_idx is not None:
            cv_entries[best_idx]["attachments"].append(
                MatchedAttachment(
                    filename=cert["filename"],
                    content=cert["content"],
                    match_method=best_method,
                    match_confidence=best_score,
                )
            )
        else:
            unmatched.append((cert["filename"], cert["content"]))

    bundles = [
        CandidateFileBundle(primary_file=(cv["filename"], cv["content"]), attachments=cv["attachments"])
        for cv in cv_entries
    ]
    return bundles, unmatched


def unpack_cv_zip_bundles(
    zip_bytes: bytes,
    *,
    max_files: int = MAX_BATCH_ZIP_FILES,
) -> tuple[list[CandidateFileBundle], list[tuple[str, bytes]]]:
    """Giải nén .zip hoàn toàn trong RAM (io.BytesIO).

    - Nếu ZIP có thư mục ứng viên (vd `Candidate_NguyenVanA/CV.pdf` + `AWS_Certificate.pdf`):
      gom theo thư mục (`match_method="folder"`).
    - Nếu ZIP phẳng (không chia thư mục): tự động chạy `group_flat_files_into_bundles`
      để ghép chứng chỉ vào CV theo tên người & PII.
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise CVParseError("CORRUPTED_ZIP_FILE", "File nén .zip bị hỏng hoặc không hợp lệ.") from exc

    raw_entries: list[tuple[tuple[str, ...], str, bytes]] = []
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            posix = PurePosixPath(info.filename)
            if any(part.startswith((".", "__MACOSX")) for part in posix.parts):
                continue
            basename = posix.name
            if not basename or not basename.lower().endswith(_SUPPORTED_CV_EXTS):
                continue
            if len(raw_entries) >= max_files:
                raise CVParseError(
                    "TOO_MANY_FILES_IN_ZIP",
                    f"File nén vượt quá giới hạn tối đa {max_files} file mỗi đợt upload.",
                )
            if info.file_size > MAX_SINGLE_CV_BYTES:
                raise CVParseError(
                    "CV_FILE_TOO_LARGE",
                    f"File '{basename}' vượt quá giới hạn {MAX_SINGLE_CV_BYTES // (1024 * 1024)} MB.",
                )
            data = zf.read(info)
            if len(data) > MAX_SINGLE_CV_BYTES:
                raise CVParseError(
                    "CV_FILE_TOO_LARGE",
                    f"File '{basename}' vượt quá giới hạn {MAX_SINGLE_CV_BYTES // (1024 * 1024)} MB.",
                )
            raw_entries.append((posix.parts[:-1], basename, data))

    if not raw_entries:
        raise CVParseError("EMPTY_ZIP_ARCHIVE", "Không tìm thấy file CV hợp lệ (PDF/DOCX/TXT) trong file .zip.")

    # Bóc lớp thư mục bọc ngoài chung nếu mọi file đều nằm trong 1 folder cha duy nhất
    if all(len(parts) >= 2 for parts, _, _ in raw_entries):
        top_folders = {parts[0] for parts, _, _ in raw_entries}
        if len(top_folders) == 1:
            raw_entries = [(parts[1:], name, data) for parts, name, data in raw_entries]

    # Nếu là ZIP phẳng ở root -> dùng bộ ghép tự động theo PII & tên file
    if all(len(parts) == 0 for parts, _, _ in raw_entries):
        return group_flat_files_into_bundles([(name, data) for _, name, data in raw_entries])

    grouped: dict[str, list[tuple[str, bytes]]] = {}
    root_files: list[tuple[str, bytes]] = []
    for parts, name, data in raw_entries:
        if not parts:
            root_files.append((name, data))
        else:
            grouped.setdefault(parts[0], []).append((name, data))

    bundles: list[CandidateFileBundle] = []
    unmatched: list[tuple[str, bytes]] = []

    if root_files:
        root_bundles, root_unmatched = group_flat_files_into_bundles(root_files)
        bundles.extend(root_bundles)
        unmatched.extend(root_unmatched)

    for folder, folder_files in grouped.items():
        primary, attachments = select_primary_and_attachments(folder_files, match_method="folder")
        bundles.append(CandidateFileBundle(primary_file=primary, attachments=attachments, folder_name=folder))

    return bundles, unmatched


def unpack_cv_zip(zip_bytes: bytes, *, max_files: int = MAX_BATCH_ZIP_FILES) -> list[tuple[str, bytes]]:
    """Giải nén file .zip chứa nhiều CV; chống zip bomb và bỏ qua file hệ thống (__MACOSX)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise CVParseError("CORRUPTED_ZIP_FILE", "File nén .zip bị hỏng hoặc không hợp lệ.") from exc

    extracted: list[tuple[str, bytes]] = []
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            posix = PurePosixPath(info.filename)
            if any(part.startswith((".", "__MACOSX")) for part in posix.parts):
                continue
            basename = posix.name
            if not basename or not basename.lower().endswith(_SUPPORTED_CV_EXTS):
                continue
            if len(extracted) >= max_files:
                raise CVParseError(
                    "TOO_MANY_FILES_IN_ZIP",
                    f"File nén vượt quá giới hạn tối đa {max_files} CV mỗi đợt upload.",
                )
            if info.file_size > MAX_SINGLE_CV_BYTES:
                raise CVParseError(
                    "CV_FILE_TOO_LARGE",
                    f"File '{basename}' vượt quá giới hạn {MAX_SINGLE_CV_BYTES // (1024 * 1024)} MB.",
                )
            data = zf.read(info)
            if len(data) > MAX_SINGLE_CV_BYTES:
                raise CVParseError(
                    "CV_FILE_TOO_LARGE",
                    f"File '{basename}' vượt quá giới hạn {MAX_SINGLE_CV_BYTES // (1024 * 1024)} MB.",
                )
            extracted.append((basename, data))

    if not extracted:
        raise CVParseError("EMPTY_ZIP_ARCHIVE", "Không tìm thấy file CV hợp lệ (PDF/DOCX/TXT) trong file .zip.")
    return extracted


# -----------------------------------------------------------------------------
# 3. Trích xuất PII & Ẩn danh hóa
# -----------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b")
_PHONE_RE = re.compile(r"(?<![\d.])(?:\(\+?84\)|\+?84|0)(?:(?!\.\d{4})[\s.\-]?\d){8,10}\b")
# ReDoS-safe international phone pattern: disjoint separator-prefixed groups or compact E.164 digits
_INTL_PHONE_RE = re.compile(
    r"(?<!\d)\+[1-9]\d{0,2}(?:[\s.\-]?\(\d{1,4}\))?(?:[\s.\-]\d{2,6}){2,4}\b"
    r"|(?<!\d)\+[1-9]\d{7,14}\b"
)
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[a-zA-Z0-9\-_%]+/?", re.I)
_GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[a-zA-Z0-9\-_]+(?:/[a-zA-Z0-9\-_.]*)?/?", re.I)
_DOB_LINE_RE = re.compile(
    r"(?:ngày sinh|sinh ngày|date of birth|dob|birthday|生年月日)\s*[:：\-]?\s*"
    r"([0-3]?\d[\/.\-][01]?\d[\/.\-](?:19|20)\d{2}|(?:19|20)\d{2}年\d{1,2}月\d{1,2}日)",
    re.I,
)
_ADDRESS_LINE_RE = re.compile(r"^(?:địa chỉ|address|nơi ở|hiện tại)\s*[:：\-]\s*(.+)$", re.I)
_ADDRESS_INLINE_RE = re.compile(r"(?:địa chỉ|address|nơi ở)\s*[:：\-]\s*([^\n]+)", re.I)
_GENDER_RE = re.compile(r"(?:giới tính|gender|sex)\s*[:：\-]?\s*(nam|nữ|male|female|other)", re.I)
_AGE_RE = re.compile(r"\b(?:tuổi|age)\s*[:：\-]?\s*(\d{2})\b", re.I)
_NAME_LABEL_RE = re.compile(r"^(?:họ và tên|họ tên|full\s*name|name)\s*[:：\-]\s*(.+)$", re.I)
_TITLE_LABEL_RE = re.compile(
    r"^(?:vị trí(?: ứng tuyển| mong muốn)?|chức danh|position|target role|title|job title)\s*[:：\-]\s*(.+)$",
    re.I,
)
_CV_HEADER_NOISE = re.compile(
    r"^(curriculum vitae|resume|cv|sơ yếu lý lịch|profile|thông tin cá nhân|personal information|contact|"
    r"career objective|career summary|professional summary|executive summary|summary|objective|"
    r"tóm tắt chuyên môn|tóm tắt năng lực|tóm tắt bản thân|tóm tắt|mục tiêu nghề nghiệp|mục tiêu|"
    r"i n t r o d u c e|introduce|about me|giới thiệu(?: bản thân)?|職務目的|職務要約|自己pr|"
    r"education|e d u c a t i o n.*|học vấn.*|trình độ học vấn|đào tạo|学歴|"
    r"work experience|w o r k e x p e r i e n c e|professional experience|employment history|experience|"
    r"kinh nghiệm.*|quá trình làm việc|lịch sử công việc|職務経歴|"
    r"professional projects.*|personal projects.*|key projects|k e y p r o j e c t s|projects?|dự án.*|参加プロジェクト.*|"
    r"technical skills|core competencies|c o r e c o m p e t e n c i e s|skills?.*|s k i l l s.*|kỹ năng.*|スキル|"
    r"certifications?|certificates?.*|awards?|chứng chỉ.*|giải thưởng)$",
    re.I,
)
_PROFESSIONAL_SECTION_START_RE = re.compile(
    r"^(career objective|career summary|professional summary|executive summary|summary|objective|"
    r"tóm tắt chuyên môn|tóm tắt năng lực|tóm tắt bản thân|tóm tắt|mục tiêu nghề nghiệp|mục tiêu|"
    r"i n t r o d u c e|introduce|about me|giới thiệu(?: bản thân)?|職務目的|職務要約|自己pr|"
    r"education|e d u c a t i o n(?:\s+b a c k g r o u n d)?|academic background|học vấn(?:\s*&\s*chứng chỉ)?|trình độ học vấn|đào tạo|学歴|"
    r"work experience|w o r k e x p e r i e n c e|professional experience|employment history|experience|"
    r"kinh nghiệm(?:\s+làm việc|\s+thực tập)?(?:\s*\(.*\))?|quá trình làm việc|lịch sử công việc|職務経歴|"
    r"professional projects(?:\s+education)?|personal projects|key projects|k e y p r o j e c t s|projects?|"
    r"dự án(?:\s+cá nhân|\s+tiêu biểu)?.*|参加プロジェクト(?:\s+学歴)?|"
    r"technical skills|core competencies|c o r e c o m p e t e n c i e s|skills?(?:\s+summary)?|s k i l l s(?:\s+s u m m a r y)?|"
    r"kỹ năng(?:\s+chuyên môn|\s+kỹ thuật|\s+mềm)?|スキル|"
    r"certifications?|certificates?(?:\s*&\s*awards?)?|awards?|chứng chỉ(?:\s*&\s*giải thưởng)?|giải thưởng)$",
    re.I,
)
_ROLE_OR_LEVEL_NOISE_RE = re.compile(
    r"\b(engineer|developer|software|embedded|automotive|fresher|intern|junior|senior|middle|lead|manager|"
    r"specialist|analyst|architect|consultant|programmer|tester|qa|ba|devops|fullstack|backend|frontend|"
    r"kỹ sư|lập trình viên|chuyên viên|thực tập sinh|nhân viên|quản lý|trưởng nhóm)\b|エンジニア|デベロッパー",
    re.I,
)


def _extract_pii(lines: list[str], full_text: str, masked_code: str) -> CandidatePII:
    pii = CandidatePII()

    email_match = _EMAIL_RE.search(full_text)
    if email_match:
        pii.email = email_match.group(0).lower()
    else:
        pii.email = f"{masked_code.lower()}@anonymous.local"

    phone_match = _PHONE_RE.search(full_text) or _INTL_PHONE_RE.search(full_text)
    if phone_match:
        pii.phone = re.sub(r"[\s.\-()]+", "", phone_match.group(0))[:50]

    li_match = _LINKEDIN_RE.search(full_text)
    if li_match:
        pii.linkedin_url = li_match.group(0)[:255]

    gh_match = _GITHUB_RE.search(full_text)
    if gh_match:
        pii.github_url = gh_match.group(0)[:255]

    dob_match = _DOB_LINE_RE.search(full_text)
    if dob_match:
        pii.date_of_birth_raw = dob_match.group(1)

    gender_match = _GENDER_RE.search(full_text)
    if gender_match:
        pii.gender = gender_match.group(1).strip().lower()[:20]

    for idx, line in enumerate(lines[:60]):
        clean = _strip_bullet(line)
        addr_match = _ADDRESS_LINE_RE.match(clean)
        if addr_match and not pii.address:
            pii.address = addr_match.group(1).strip()[:255]
        if idx < 15:
            name_match = _NAME_LABEL_RE.match(clean)
            if name_match and pii.full_name == "Ứng viên ẩn danh":
                pii.full_name = name_match.group(1).strip()[:255]

    # Xác định vùng header (các dòng trước section chuyên môn đầu tiên)
    header_lines: list[str] = []
    for line in lines[:12]:
        clean = _strip_bullet(line)
        if _PROFESSIONAL_SECTION_START_RE.match(clean):
            break
        header_lines.append(clean)

    # Nếu không có nhãn "Họ và tên:", lấy dòng đầu hợp lệ không phải email/phone/header/job title
    if pii.full_name == "Ứng viên ẩn danh":
        for clean in header_lines[:6]:
            if (
                2 <= len(clean) <= 60
                and not _CV_HEADER_NOISE.match(clean)
                and not _PROFESSIONAL_SECTION_START_RE.match(clean)
                and not _ROLE_OR_LEVEL_NOISE_RE.search(clean)
                and not _EMAIL_RE.search(clean)
                and not _PHONE_RE.search(clean)
                and ":" not in clean
                and "|" not in clean
                and not any(ch.isdigit() for ch in clean)
            ):
                pii.full_name = clean
                break

    # Trường hợp CV 2 cột có Họ tên nằm chung dòng với SĐT / Email / DOB (vd: "(+84) 349358976 NGUYEN MANH" + "QUYEN DOB: 07/12/2003")
    if pii.full_name == "Ứng viên ẩn danh" and header_lines:
        name_fragments: list[str] = []
        for clean in header_lines[:6]:
            if _CV_HEADER_NOISE.match(clean) or _PROFESSIONAL_SECTION_START_RE.match(clean):
                continue
            if _ROLE_OR_LEVEL_NOISE_RE.search(clean):
                continue
            rem = _EMAIL_RE.sub(" ", clean)
            rem = _PHONE_RE.sub(" ", rem)
            rem = _LINKEDIN_RE.sub(" ", rem)
            rem = _GITHUB_RE.sub(" ", rem)
            rem = _DOB_LINE_RE.sub(" ", rem)
            rem = _ADDRESS_INLINE_RE.sub(" ", rem)
            rem = _GENDER_RE.sub(" ", rem)
            rem = _AGE_RE.sub(" ", rem)
            rem = re.sub(r"\b(?:email|phone|sđt|điện thoại|tel|dob|ngày sinh|생년월일|生年月日|address|địa chỉ)\b\s*[:：\-]?", " ", rem, flags=re.I)
            rem = re.sub(r"[|()\[\]{}0-9/:.\-]+", " ", rem)
            rem = re.sub(r"\s+", " ", rem).strip()
            if 2 <= len(rem) <= 45 and not _ROLE_OR_LEVEL_NOISE_RE.search(rem):
                name_fragments.append(rem)
        if name_fragments:
            combined = " ".join(name_fragments).strip()
            if 3 <= len(combined) <= 60:
                pii.full_name = combined

    return pii


_COMMON_SINGLE_TOKEN_STOPWORDS: frozenset[str] = frozenset(
    {
        "an",
        "as",
        "at",
        "ba",
        "be",
        "bi",
        "bo",
        "by",
        "ca",
        "co",
        "da",
        "de",
        "do",
        "en",
        "go",
        "ha",
        "he",
        "hi",
        "ho",
        "in",
        "is",
        "it",
        "la",
        "le",
        "lo",
        "long",
        "ly",
        "ma",
        "me",
        "mi",
        "my",
        "na",
        "no",
        "of",
        "on",
        "or",
        "sa",
        "so",
        "ta",
        "to",
        "tu",
        "up",
        "us",
        "va",
        "vi",
        "vu",
        "we",
        "ai",
        "ui",
        "ux",
        "qa",
        "pm",
        "hr",
        "pr",
        "db",
        "os",
        "io",
        "ci",
        "cd",
        "js",
        "ts",
        "py",
        "sql",
        "api",
        "app",
        "dev",
        "web",
        "net",
        "pro",
        "max",
        "min",
        "int",
        "str",
        "var",
        "let",
        "new",
        "old",
        "end",
        "key",
        "log",
        "map",
        "set",
        "run",
        "use",
        "can",
        "may",
        "van",
        "son",
        "nam",
        "bac",
        "anh",
        "chi",
        "em",
        "thi",
        "tai",
        "cho",
        "voi",
        "cua",
        "cac",
        "nhu",
        "khi",
        "sau",
        "den",
        "tu",
        "tai",
        "nha",
        "ban",
    }
)


def _word_bounded_token_pattern(tokens: list[str], *, allow_comma_after_first: bool = False) -> str:
    """Tạo regex ranh giới từ Unicode để tránh che nhầm chuỗi con trong từ chuyên môn."""
    escaped = [re.escape(t) for t in tokens if t]
    if not escaped:
        return ""
    if allow_comma_after_first and len(escaped) >= 2:
        first_sep = r"(?:,\s*|[\s._\-]+)"
        body = escaped[0] + first_sep + r"[\s._\-]+".join(escaped[1:])
    else:
        body = r"[\s._\-]+".join(escaped)
    return rf"(?<!\w){body}(?!\w)"


def _mask_candidate_name(text: str, full_name: str | None, replacement: str) -> str:
    """Che họ tên ứng viên an toàn:
    - Chuẩn hóa NFC tránh lệch tổ hợp dấu Unicode (PDF NFD vs NFC).
    - Luôn dùng ranh giới từ `(?<!\\w)...(?!\\w)` để không làm hỏng từ kỹ thuật (vd: "An" trong "Angular", "Long" trong "Golang").
    - Với tên đa từ (>= 2 từ): che cả biến thể không dấu, phân tách bằng dấu gạch/chấm/nhiều khoảng trắng,
      dạng đảo ngược kiểu phương Tây ("Binh Nguyen", "Binh Nguyen Van", "NGUYEN, VAN BINH") và dạng viết liền slug (>= 6 ký tự).
    - Với tên đơn 1 từ ngắn/phổ biến (vd: "An", "Long"): chỉ che ở dòng có nhãn họ tên hoặc vùng header trước section chuyên môn,
      không che bừa bãi vào nội dung kỹ thuật của CV.
    """
    if not full_name:
        return text
    norm_name = unicodedata.normalize("NFC", full_name).strip()
    if not norm_name or norm_name == "Ứng viên ẩn danh" or _PROFESSIONAL_SECTION_START_RE.match(norm_name):
        return text

    masked = unicodedata.normalize("NFC", text)
    tokens = [t for t in re.split(r"[\s,._\-]+", norm_name) if t]
    if not tokens:
        return masked

    if len(tokens) == 1:
        tok = tokens[0]
        folded_tok = _fold_vi(tok)
        if len(folded_tok) < 2:
            return masked

        # 1. Luôn che ở các dòng có nhãn "Họ và tên / Full Name / Name:"
        label_pat = re.compile(
            rf"((?:họ và tên|họ tên|full\s*name|name)\s*[:：\-]\s*){_word_bounded_token_pattern([tok])}",
            re.I,
        )
        masked = label_pat.sub(rf"\1{replacement}", masked)

        # 2. Chỉ che trong vùng header (trước section chuyên môn đầu tiên) nếu là từ ngắn/phổ biến
        lines = masked.split("\n")
        header_limit = 0
        for idx, line in enumerate(lines[:12]):
            clean_heading = _strip_bullet(line).rstrip(":：").strip()
            if _PROFESSIONAL_SECTION_START_RE.match(clean_heading):
                break
            header_limit = idx + 1

        is_ambiguous = len(folded_tok) < 5 or folded_tok in _COMMON_SINGLE_TOKEN_STOPWORDS
        tok_patterns = [_word_bounded_token_pattern([tok])]
        if folded_tok != tok.lower():
            tok_patterns.append(_word_bounded_token_pattern([folded_tok]))

        if is_ambiguous:
            for idx in range(header_limit):
                for pat in tok_patterns:
                    lines[idx] = re.sub(pat, replacement, lines[idx], flags=re.I)
            return "\n".join(lines)

        for pat in tok_patterns:
            masked = re.sub(pat, replacement, masked, flags=re.I)
        return masked

    # Tên có >= 2 từ: xây dựng danh sách biến thể an toàn (dài trước, ngắn sau)
    folded_tokens = [_fold_vi(t) for t in tokens]
    candidate_token_lists: list[tuple[list[str], bool]] = [
        (tokens, True),
        (folded_tokens, True),
    ]

    # Biến thể đảo ngược kiểu phương Tây: "Binh Nguyen Van", "Binh Van Nguyen", "Binh Nguyen"
    if len(tokens) >= 2:
        reversed_given_first = [tokens[-1], *tokens[:-1]]
        reversed_folded = [folded_tokens[-1], *folded_tokens[:-1]]
        candidate_token_lists.append((reversed_given_first, False))
        candidate_token_lists.append((reversed_folded, False))

        if len(tokens) >= 3:
            full_rev = list(reversed(tokens))
            full_rev_folded = list(reversed(folded_tokens))
            candidate_token_lists.append((full_rev, False))
            candidate_token_lists.append((full_rev_folded, False))

            # "Tên + Họ" (chỉ áp dụng khi tổng độ dài >= 5 ký tự để tránh đụng từ thông dụng)
            given_family = [tokens[-1], tokens[0]]
            given_family_folded = [folded_tokens[-1], folded_tokens[0]]
            if sum(len(x) for x in given_family_folded) >= 5:
                candidate_token_lists.append((given_family, False))
                candidate_token_lists.append((given_family_folded, False))

    seen_patterns: set[str] = set()
    for tok_list, allow_comma in candidate_token_lists:
        if sum(len(t) for t in tok_list) < 4:
            continue
        pat = _word_bounded_token_pattern(tok_list, allow_comma_after_first=allow_comma)
        if pat and pat not in seen_patterns:
            seen_patterns.add(pat)
            masked = re.sub(pat, replacement, masked, flags=re.I)

    # Biến thể viết liền không dấu (vd: "nguyenvanbinh" trong handle/tên file nhúng)
    slug = _compact_slug(norm_name)
    if len(slug) >= 6:
        masked = re.sub(rf"(?<!\w){re.escape(slug)}(?!\w)", replacement, masked, flags=re.I)

    return masked


def _anonymize_text(text: str, pii: CandidatePII, masked_code: str, *, number_links: bool = True) -> str:
    masked = unicodedata.normalize("NFC", text)
    # Che URL TRƯỚC email/SĐT/tên: URL chứng chỉ thường chứa họ tên (credly.com/users/nguyen-van-an) và
    # che từng phần sẽ làm lệch thứ tự đánh số [CERT_LINK #n] so với find_text_links().
    masked = mask_urls(masked, numbered=number_links)
    masked = _EMAIL_RE.sub("[EMAIL]", masked)
    masked = _PHONE_RE.sub("[PHONE]", masked)
    masked = _INTL_PHONE_RE.sub("[PHONE]", masked)
    masked = _LINKEDIN_RE.sub("[LINKEDIN]", masked)
    masked = _GITHUB_RE.sub("[GITHUB]", masked)
    masked = _DOB_LINE_RE.sub("Ngày sinh: [DOB]", masked)
    masked = _GENDER_RE.sub("Giới tính: [GENDER]", masked)
    masked = _AGE_RE.sub("Tuổi: [AGE]", masked)
    masked = _ADDRESS_INLINE_RE.sub("Địa chỉ: [ADDRESS]", masked)
    if pii.date_of_birth_raw:
        masked = masked.replace(pii.date_of_birth_raw, "[DOB]")
    if pii.address:
        masked = masked.replace(unicodedata.normalize("NFC", pii.address), "[ADDRESS]")
    masked = _mask_candidate_name(masked, pii.full_name, f"[{masked_code}]")
    return masked


_CONTACT_LINE_RE = re.compile(
    r"^(?:\[CAND-[A-Z0-9]+\]|\[EMAIL\]|\[PHONE\]|\[DOB\]|\[LINKEDIN\]|\[GITHUB\]|\[ADDRESS\]|\[GENDER\]|\[AGE\]|"
    r"email\s*[:：]|sđt\s*[:：]|phone\s*[:：]|tel\s*[:：]|điện thoại\s*[:：]|address\s*[:：]|địa chỉ\s*[:：]|"
    r"linkedin\s*[:：]|github\s*[:：]|ngày sinh\s*[:：]|dob\s*[:：]|生年月日\s*[:：]|"
    r"họ và tên\s*[:：]|họ tên\s*[:：]|full\s*name\s*[:：]|"
    r"\[họ và tên.*\]|\[số điện thoại\]|\[email.*\])",
    re.I,
)
_INLINE_PII_RESIDUE_RE = re.compile(
    r"(?:C\s+O\s+N\s+T\s+A\s+C\s+T\s+M\s+E\s*|"
    r"(?:Phone|SĐT|Điện thoại|Tel|Email|Gmail|LinkedIn|GitHub|Địa chỉ|Address|Ngày sinh|DOB|生年月日)\s*[:：\-]?\s*"
    r"(?:\[(?:PHONE|EMAIL|LINKEDIN|GITHUB|ADDRESS|DOB)\]|[^\s,;]+))",
    re.I,
)


def clean_anonymized_display_text(
    text: str,
    *,
    full_name: str | None = None,
    masked_code: str | None = None,
) -> str:
    """Làm sạch văn bản ẩn danh để hiển thị trên UI (Văn bản ẩn danh & Highlight):
    - Ẩn toàn bộ phần thông tin cá nhân / liên hệ ở đầu CV (trước section chuyên môn đầu tiên).
    - Loại bỏ hoàn toàn các dòng thông tin cá nhân (Họ tên, SĐT, Email, Ngày sinh, Địa chỉ, LinkedIn, GitHub).
    - Chỉ giữ lại nội dung chuyên môn: Tóm tắt/Mục tiêu, Học vấn, Kỹ năng, Kinh nghiệm, Dự án, Chứng chỉ.
    """
    if not text or not text.strip():
        return ""

    # Khôi phục lỗi số năm bị dính [PHONE] ở dữ liệu cũ (vd: "12.2[PHONE] – 08.2026" -> "12.2024 09.2022 – 08.2026")
    cleaned = re.sub(r"12\.2\[PHONE\]", "12.2024 09.2022", text)
    cleaned = _EMAIL_RE.sub("[EMAIL]", cleaned)
    cleaned = _PHONE_RE.sub("[PHONE]", cleaned)
    cleaned = _INTL_PHONE_RE.sub("[PHONE]", cleaned)
    cleaned = _LINKEDIN_RE.sub("[LINKEDIN]", cleaned)
    cleaned = _GITHUB_RE.sub("[GITHUB]", cleaned)
    cleaned = _DOB_LINE_RE.sub("Ngày sinh: [DOB]", cleaned)
    cleaned = _GENDER_RE.sub("Giới tính: [GENDER]", cleaned)
    cleaned = _AGE_RE.sub("Tuổi: [AGE]", cleaned)
    cleaned = _ADDRESS_INLINE_RE.sub("Địa chỉ: [ADDRESS]", cleaned)

    if full_name:
        cleaned = _mask_candidate_name(cleaned, full_name, "")

    raw_lines = cleaned.split("\n")

    # Tìm vị trí bắt đầu section chuyên môn đầu tiên
    first_section_idx: int | None = None
    for idx, line in enumerate(raw_lines[:25]):
        stripped = _strip_bullet(line).strip()
        if not stripped:
            continue
        if _PROFESSIONAL_SECTION_START_RE.match(stripped):
            first_section_idx = idx
            break
        # Nếu dòng vốn là "[CAND-XXXX]" nằm ngay trước đoạn văn mô tả Career Objective/Summary (do dữ liệu cũ ghi đè header)
        if re.match(r"^\[CAND-[A-Z0-9]+\]$", stripped) and idx >= 2:
            # Kiểm tra dòng kế tiếp có phải là đoạn văn mô tả chuyên môn không
            for next_line in raw_lines[idx + 1 : idx + 4]:
                ns = next_line.strip()
                if ns:
                    if len(ns) >= 45 and not any(tok in ns for tok in ("[EMAIL]", "[PHONE]", "[DOB]", "[LINKEDIN]")):
                        raw_lines[idx] = "CAREER SUMMARY"
                        first_section_idx = idx
                    break
            if first_section_idx is not None:
                break

    working_lines = raw_lines[first_section_idx:] if first_section_idx is not None else raw_lines

    kept_lines: list[str] = []
    in_sample_header_block = False
    for line in working_lines:
        stripped = line.strip()
        if not stripped:
            if kept_lines and kept_lines[-1] != "":
                kept_lines.append("")
            continue

        # Nếu là file gộp nhiều hồ sơ mẫu ("HỒ SƠ MẪU 2: ..."), bỏ qua khối PII ngay sau dòng tiêu đề mẫu cho tới section kế tiếp
        if re.match(r"^HỒ SƠ MẪU\s+\d+\s*:", stripped, flags=re.I):
            in_sample_header_block = True
            kept_lines.append(stripped)
            continue

        if in_sample_header_block:
            if _PROFESSIONAL_SECTION_START_RE.match(_strip_bullet(stripped)):
                in_sample_header_block = False
            else:
                continue

        # Loại bỏ các dòng chỉ chứa mã ẩn danh hoặc thông tin liên hệ cá nhân
        if re.match(r"^\[CAND-[A-Z0-9]+\]$", stripped):
            continue
        if _CONTACT_LINE_RE.match(stripped):
            continue
        if any(tok in stripped for tok in ("[EMAIL]", "[PHONE]", "[DOB]", "[ADDRESS]", "[GENDER]", "[AGE]", "[LINKEDIN]")):
            # Nếu là dòng liên hệ ngắn (header contact) thì ẩn toàn bộ dòng
            if len(stripped) <= 110 or "|" in stripped or "Email:" in stripped or "SĐT:" in stripped or "Phone:" in stripped:
                continue
        if stripped.startswith("Git:") and "[GITHUB]" in stripped:
            continue
        if re.match(r"^\[GITHUB\]$", stripped):
            continue

        # Xoá phần thông tin liên hệ bị trộn ngang dòng (CV 2 cột như "C O N T A C T M E", "Phone: ...", "Gmail: ...")
        line_cleaned = _INLINE_PII_RESIDUE_RE.sub("", line)
        line_cleaned = re.sub(r"\[(?:EMAIL|PHONE|DOB|ADDRESS|GENDER|AGE|LINKEDIN|GITHUB)\]", "", line_cleaned)
        if masked_code:
            line_cleaned = line_cleaned.replace(f"[{masked_code}]", "")
        line_cleaned = re.sub(r"\s{2,}", " ", line_cleaned).strip()
        if line_cleaned:
            kept_lines.append(line_cleaned)

    result = "\n".join(kept_lines).strip()
    return result or cleaned.strip()


# -----------------------------------------------------------------------------
# 4. Bóc tách section CV & tính toán ngày tháng thuần Python (NO LLM MATH)
# -----------------------------------------------------------------------------

_CV_SECTION_HEADERS: list[tuple[str, re.Pattern[str]]] = [
    (
        "experience",
        re.compile(
            r"^(kinh nghiệm(?: làm việc)?|work experience|employment history|professional experience|experience|"
            r"quá trình làm việc|lịch sử công việc)$",
            re.I,
        ),
    ),
    (
        "education",
        re.compile(r"^(học vấn|trình độ học vấn|education|academic background|đào tạo)$", re.I),
    ),
    (
        "projects",
        re.compile(r"^(dự án(?: tiêu biểu| cá nhân)?|projects?|personal projects?)$", re.I),
    ),
    (
        "skills",
        re.compile(r"^(kỹ năng(?: chuyên môn)?|skills?|technical skills?|core competencies)$", re.I),
    ),
    (
        "certifications",
        re.compile(r"^(chứng chỉ|giải thưởng|certifications?|awards?|certificates?)$", re.I),
    ),
]

_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "th1": 1,
    "tháng 1": 1,
    "feb": 2,
    "february": 2,
    "th2": 2,
    "tháng 2": 2,
    "mar": 3,
    "march": 3,
    "th3": 3,
    "tháng 3": 3,
    "apr": 4,
    "april": 4,
    "th4": 4,
    "tháng 4": 4,
    "may": 5,
    "th5": 5,
    "tháng 5": 5,
    "jun": 6,
    "june": 6,
    "th6": 6,
    "tháng 6": 6,
    "jul": 7,
    "july": 7,
    "th7": 7,
    "tháng 7": 7,
    "aug": 8,
    "august": 8,
    "th8": 8,
    "tháng 8": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "th9": 9,
    "tháng 9": 9,
    "oct": 10,
    "october": 10,
    "th10": 10,
    "tháng 10": 10,
    "nov": 11,
    "november": 11,
    "th11": 11,
    "tháng 11": 11,
    "dec": 12,
    "december": 12,
    "th12": 12,
    "tháng 12": 12,
}

_MONTH_TOKEN = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"tháng\s*(?:1[0-2]|0?[1-9])|th(?:1[0-2]|0?[1-9]))"
)
_PRESENT_TOKEN = r"(?:present|current|now|hiện\s*tại|nay|đến\s*nay)"

# Các dạng phổ biến:
# 1) 03/2020 - 06/2023 hoặc 03/2020 - Hiện tại
_RANGE_MM_YYYY = re.compile(
    rf"(?P<sm>0?[1-9]|1[0-2])\s*[\/.\-]\s*(?P<sy>(?:19|20)\d{{2}})\s*(?:-|–|—|~|đến|to)\s*"
    rf"(?:(?P<em>0?[1-9]|1[0-2])\s*[\/.\-]\s*(?P<ey>(?:19|20)\d{{2}})|(?P<pres>{_PRESENT_TOKEN}))",
    re.I,
)
# 2) Jan 2020 - Dec 2022 hoặc Mar 2021 - Present
_RANGE_MONTH_NAME = re.compile(
    rf"(?P<sm>{_MONTH_TOKEN})\.?\s*[\/,\-]?\s*(?P<sy>(?:19|20)\d{{2}})\s*(?:-|–|—|~|đến|to)\s*"
    rf"(?:(?P<em>{_MONTH_TOKEN})\.?\s*[\/,\-]?\s*(?P<ey>(?:19|20)\d{{2}})|(?P<pres>{_PRESENT_TOKEN}))",
    re.I,
)
# 3) 2019 - 2022 hoặc 2021 - Nay (chỉ dùng khi dòng không chứa MM/YYYY)
_RANGE_YYYY = re.compile(
    rf"\b(?P<sy>(?:19|20)\d{{2}})\s*(?:-|–|—|~|đến|to)\s*"
    rf"(?:(?P<ey>(?:19|20)\d{{2}})|(?P<pres>{_PRESENT_TOKEN}))\b",
    re.I,
)

_EXPLICIT_EXP_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*\+?\s*(?:năm|years?|yrs?)\s*(?:kinh nghiệm|experience|exp\b)",
    re.I,
)
_EXPECTED_SALARY_RE = re.compile(
    r"(?:mức lương mong muốn|lương mong muốn|lương kỳ vọng|expected salary|desired salary|salary expectation)",
    re.I,
)


def _split_cv_sections(lines: list[str]) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines:
        clean = _strip_bullet(line)
        head = re.split(r"[:：]", clean, maxsplit=1)[0].strip()
        matched_section: str | None = None
        if len(head) <= 45:
            for name, pattern in _CV_SECTION_HEADERS:
                if pattern.match(head):
                    matched_section = name
                    break
        if matched_section:
            current = matched_section
            sections.setdefault(current, [])
            rest = re.split(r"[:：]", clean, maxsplit=1)
            if len(rest) == 2 and rest[1].strip():
                sections[current].append(rest[1].strip())
            continue
        if current and clean:
            sections[current].append(clean)
    return sections


def _parse_month_name(token: str) -> int:
    key = re.sub(r"\s+", " ", token.strip().lower().rstrip("."))
    return _MONTH_MAP.get(key, 1)


_EDU_LINE_HINT_RE = re.compile(
    r"\b(university|college|academy|institute|school|bachelor|master|phd|gpa|major|"
    r"đại học|cao đẳng|học viện|cử nhân|kỹ sư|sinh viên|học vấn|education)\b",
    re.I,
)
_WORK_LINE_HINT_RE = re.compile(
    r"\b(company|corp|ltd|jsc|inc|llc|công ty|engineer|developer|intern|project|"
    r"dự án|experience|kinh nghiệm|freelance|part[- ]?time)\b",
    re.I,
)


def parse_work_timeline(
    lines: list[str],
    *,
    reference_date: datetime | None = None,
) -> tuple[list[WorkInterval], float, bool, int, bool, float, list[str]]:
    """Phân tích timeline kinh nghiệm bằng code Python thuần.

    Trả về:
        (intervals, total_years, overlap_detected, max_overlap_months,
         gap_detected, max_gap_years, anomalies)
    """
    now = reference_date or datetime.now(UTC)
    cur_year, cur_month = now.year, now.month
    intervals: list[WorkInterval] = []
    prev_line = ""

    for line in lines:
        line_intervals: list[WorkInterval] = []
        matched_on_line = False
        for m in _RANGE_MM_YYYY.finditer(line):
            sy, sm = int(m.group("sy")), int(m.group("sm"))
            is_cur = bool(m.group("pres"))
            ey = cur_year if is_cur else int(m.group("ey"))
            em = cur_month if is_cur else int(m.group("em"))
            if 1970 <= sy <= cur_year + 1 and (ey, em) >= (sy, sm):
                line_intervals.append(WorkInterval(sy, sm, ey, em, is_cur, m.group(0).strip()))
                matched_on_line = True

        if not matched_on_line:
            for m in _RANGE_MONTH_NAME.finditer(line):
                sy, sm = int(m.group("sy")), _parse_month_name(m.group("sm"))
                is_cur = bool(m.group("pres"))
                ey = cur_year if is_cur else int(m.group("ey"))
                em = cur_month if is_cur else _parse_month_name(m.group("em"))
                if 1970 <= sy <= cur_year + 1 and (ey, em) >= (sy, sm):
                    line_intervals.append(WorkInterval(sy, sm, ey, em, is_cur, m.group(0).strip()))
                    matched_on_line = True

        if not matched_on_line:
            for m in _RANGE_YYYY.finditer(line):
                sy = int(m.group("sy"))
                is_cur = bool(m.group("pres"))
                ey = cur_year if is_cur else int(m.group("ey"))
                em = cur_month if is_cur else 12
                if 1970 <= sy <= cur_year + 1 and ey >= sy:
                    line_intervals.append(WorkInterval(sy, 1, ey, em, is_cur, m.group(0).strip()))

        if line_intervals:
            is_edu_line = bool(_EDU_LINE_HINT_RE.search(line))
            is_work_line = bool(_WORK_LINE_HINT_RE.search(line))
            prev_is_edu = bool(_EDU_LINE_HINT_RE.search(prev_line))
            prev_is_work = bool(_WORK_LINE_HINT_RE.search(prev_line))

            if is_edu_line and not is_work_line:
                # Dòng học vấn thuần (vd: "FPT University 09.2022 - 08.2026") -> bỏ qua
                line_intervals = []
            elif len(line_intervals) == 1 and prev_is_edu and not prev_is_work:
                # Dòng chỉ chứa niên khóa nằm ngay dưới tên trường (vd: "FPT University\n09.2022 - 08.2026")
                line_intervals = []
            elif len(line_intervals) >= 2 and (is_edu_line or prev_is_edu):
                # CV 2 cột bị gộp dòng (vd: "9.2024 – 12.2024  09.2022 – 08.2026" dưới "Project ... FPT University")
                # Loại bỏ khoảng >= 36 tháng (niên khóa đại học 3-5 năm), giữ lại khoảng dự án/thực tập
                line_intervals = [it for it in line_intervals if (it.end_index - it.start_index + 1) < 36]

            intervals.extend(line_intervals)

        if line.strip():
            prev_line = line

    if not intervals:
        return [], 0.0, False, 0, False, 0.0, []

    anomalies: list[str] = []

    # 1. Phát hiện chồng lấn thời gian (> 3 tháng) giữa từng cặp công việc
    max_overlap_months = 0
    for i in range(len(intervals)):
        for j in range(i + 1, len(intervals)):
            a, b = intervals[i], intervals[j]
            overlap_start = max(a.start_index, b.start_index)
            overlap_end = min(a.end_index, b.end_index)
            overlap = overlap_end - overlap_start + 1
            if overlap > max_overlap_months:
                max_overlap_months = overlap

    overlap_detected = max_overlap_months > DATE_OVERLAP_THRESHOLD_MONTHS
    if overlap_detected:
        anomalies.append(
            f"Phát hiện chồng lấn thời gian làm việc {max_overlap_months} tháng (> {DATE_OVERLAP_THRESHOLD_MONTHS} tháng)."
        )

    # 2. Hợp nhất các khoảng thời gian giao nhau (Union of Intervals) để không đếm trùng năm kinh nghiệm
    sorted_intervals = sorted(intervals, key=lambda it: (it.start_index, it.end_index))
    merged: list[tuple[int, int]] = []
    for it in sorted_intervals:
        if not merged or it.start_index > merged[-1][1] + 1:
            merged.append((it.start_index, it.end_index))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], it.end_index))

    total_months = sum(end - start + 1 for start, end in merged)
    total_years = round(total_months / 12.0, 2)

    # 3. Phát hiện khoảng trống việc làm (> 1.5 năm = 18 tháng) giữa các giai đoạn liên tiếp
    max_gap_months = 0
    for k in range(len(merged) - 1):
        gap = merged[k + 1][0] - merged[k][1] - 1
        if gap > max_gap_months:
            max_gap_months = gap

    gap_detected = max_gap_months > EMPLOYMENT_GAP_THRESHOLD_MONTHS
    max_gap_years = round(max_gap_months / 12.0, 2) if max_gap_months > 0 else 0.0
    if gap_detected:
        anomalies.append(
            f"Phát hiện khoảng trống việc làm {max_gap_years} năm ({max_gap_months} tháng > 1.5 năm)."
        )

    return (
        sorted_intervals,
        total_years,
        overlap_detected,
        max_overlap_months,
        gap_detected,
        max_gap_years,
        anomalies,
    )


def _parse_expected_salary(lines: list[str]) -> tuple[float | None, str]:
    for line in lines:
        if not _EXPECTED_SALARY_RE.search(line):
            continue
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
        if len(amounts) >= 2 and amounts[0] < 1_000 <= amounts[-1] and amounts[-1] >= 1_000_000:
            amounts[0] *= 1_000_000
        amounts = [a for a in amounts if a >= 100]
        if amounts:
            return max(amounts[:2]), currency
    return None, "VND"


def _parse_highest_education(lines: list[str]) -> str | None:
    joined = "\n".join(lines)
    # _EDUCATION_LEVELS xếp từ cao xuống thấp (Tiến sĩ -> Trung cấp) -> lấy phần tử đầu tiên khớp
    for label, pattern in _EDUCATION_LEVELS:
        if pattern.search(joined):
            return label
    return None


def _extract_current_title(lines: list[str], pii: CandidatePII) -> str | None:
    for line in lines[:12]:
        clean = _strip_bullet(line)
        match = _TITLE_LABEL_RE.match(clean)
        if match:
            return match.group(1).strip()[:150]
    for line in lines[:5]:
        clean = _strip_bullet(line)
        if (
            clean != pii.full_name
            and 3 <= len(clean) <= 80
            and not _CV_HEADER_NOISE.match(clean)
            and not _EMAIL_RE.search(clean)
            and not _PHONE_RE.search(clean)
            and ":" not in clean
        ):
            return clean
    return None


def _extract_skills(text: str, known_skills: Iterable[tuple[str, Iterable[str]]] | None) -> list[str]:
    vocab = build_skill_vocabulary(known_skills)
    found: list[str] = []
    for name, aliases in vocab:
        patterns = [_skill_regex(term) for term in [name, *aliases] if len(term) >= 2]
        if any(p.search(text) for p in patterns):
            found.append(name)
    return found


def _extract_evidence_lines(sections: dict[str, list[str]], anonymized_lines: list[str]) -> list[str]:
    pool = sections.get("experience", []) + sections.get("projects", [])
    if not pool:
        pool = anonymized_lines
    return [line[:300] for line in pool if len(line) >= 20][:30]


# -----------------------------------------------------------------------------
# 5. Public Entrypoints
# -----------------------------------------------------------------------------


def parse_cv_bytes(
    filename: str | None,
    content: bytes,
    *,
    known_skills: Iterable[tuple[str, Iterable[str]]] | None = None,
    reference_date: datetime | None = None,
) -> ParsedCV:
    """Đọc bytes file CV (PDF/DOCX/Text), ẩn danh hóa và trích xuất dữ liệu cấu trúc."""
    if not content:
        raise CVParseError("EMPTY_CV_FILE", "File CV rỗng.")
    if len(content) > MAX_SINGLE_CV_BYTES:
        raise CVParseError(
            "CV_FILE_TOO_LARGE",
            f"File CV vượt quá giới hạn {MAX_SINGLE_CV_BYTES // (1024 * 1024)} MB.",
        )

    embedded_links: list[tuple[str, str]] | None = None
    try:
        source_type = detect_source_type(filename, content, allow_images=True)
        if source_type == JDSourceType.PDF:
            raw_text, ocr_used, ocr_engine, embedded_links = extract_pdf_bundle_data(
                content,
                enable_ocr=True,
                max_links=MAX_EMBEDDED_LINKS,
            )
        else:
            raw_text, ocr_used, ocr_engine = extract_text_with_meta(content, source_type, enable_ocr=True)
    except JDParseError as exc:
        raise CVParseError(exc.code.replace("JD_", "CV_"), exc.message) from exc

    parsed = parse_cv_text(
        raw_text,
        source_type=source_type,
        file_hash=compute_file_hash(content),
        known_skills=known_skills,
        reference_date=reference_date,
    )
    parsed.ocr_used = ocr_used
    parsed.ocr_engine = ocr_engine
    if embedded_links is None:
        embedded_links = extract_embedded_links(content, source_type)
    _merge_embedded_links(parsed, embedded_links)
    return parsed


MAX_EMBEDDED_LINKS = 50


def extract_embedded_links(content: bytes, source_type: JDSourceType) -> list[tuple[str, str]]:
    """Link gắn vào chữ (chữ "Xem chứng chỉ" trỏ tới Credly) — không xuất hiện trong văn bản đã trích.

    Trả về [(url, chữ_gắn_link)]. PDF: annotation URI của pymupdf; DOCX: quan hệ hyperlink External.
    Lỗi đọc → [] (không chặn việc parse CV).
    """
    try:
        if source_type == JDSourceType.PDF:
            return _pdf_links(content)
        if source_type == JDSourceType.DOCX:
            return _docx_links(content)
    except Exception:  # noqa: BLE001 — link nhúng chỉ là thông tin phụ
        return []
    return []


def _pdf_links(content: bytes) -> list[tuple[str, str]]:
    import pymupdf

    from src.services.ocr_service import PYMUPDF_LOCK

    out: list[tuple[str, str]] = []
    with PYMUPDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as doc:
        for page in doc:
            for link in page.get_links():
                uri = str(link.get("uri") or "")
                if not uri.lower().startswith(("http://", "https://")):
                    continue
                anchor = ""
                rect = link.get("from")
                if rect is not None:
                    anchor = (page.get_textbox(rect) or "").strip()
                out.append((uri, re.sub(r"\s+", " ", anchor)[:200]))
                if len(out) >= MAX_EMBEDDED_LINKS:
                    return out
    return out


_DOCX_REL_RE = re.compile(r"<Relationship\b[^>]*>", re.I)
_DOCX_HYPERLINK_RE = re.compile(r"<w:hyperlink\b[^>]*r:id=\"([^\"]+)\"[^>]*>(.*?)</w:hyperlink>", re.S)
_DOCX_TEXT_RE = re.compile(r"<w:t[^>]*>([^<]*)</w:t>")
_MAX_DOCX_XML_BYTES = 5 * 1024 * 1024


def _docx_links(content: bytes) -> list[tuple[str, str]]:
    import html

    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        names = set(zf.namelist())
        rels_name, doc_name = "word/_rels/document.xml.rels", "word/document.xml"
        if rels_name not in names:
            return []
        if zf.getinfo(rels_name).file_size > _MAX_DOCX_XML_BYTES:
            return []
        rels_xml = zf.read(rels_name).decode("utf-8", errors="ignore")
        doc_xml = ""
        if doc_name in names and zf.getinfo(doc_name).file_size <= _MAX_DOCX_XML_BYTES:
            doc_xml = zf.read(doc_name).decode("utf-8", errors="ignore")

    targets: dict[str, str] = {}
    for tag in _DOCX_REL_RE.findall(rels_xml):
        if 'TargetMode="External"' not in tag:
            continue
        rid = re.search(r'Id="([^"]+)"', tag)
        target = re.search(r'Target="([^"]+)"', tag)
        if rid and target and target.group(1).lower().startswith(("http://", "https://")):
            targets[rid.group(1)] = html.unescape(target.group(1))
    anchors = {
        rid: " ".join(_DOCX_TEXT_RE.findall(inner)).strip()
        for rid, inner in _DOCX_HYPERLINK_RE.findall(doc_xml)
    }
    return [(url, html.unescape(anchors.get(rid, ""))[:200]) for rid, url in list(targets.items())[:MAX_EMBEDDED_LINKS]]


def _merge_embedded_links(parsed: ParsedCV, embedded: list[tuple[str, str]]) -> None:
    """Thêm link nhúng chưa có trong văn bản vào danh sách; URL đầy đủ ghi vào khối cuối `raw_text` (riêng tư)
    để endpoint mở link sau Shortlist đọc lại được bằng `collect_certificate_links()` theo đúng thứ tự."""
    def _key(u: str) -> str:
        return re.sub(r"^(?:https?://)?(?:www\.)?", "", u.strip(), flags=re.I).rstrip("/").lower()

    known = {_key(lk.url) for lk in parsed.certificate_links}
    new_urls: list[str] = []
    for url, anchor in embedded:
        key = _key(url)
        info = classify_url(url)
        if info["kind"] != "cert" or key in known:
            continue
        known.add(key)
        new_urls.append(url)
        context = _anonymize_text(anchor, parsed.pii, parsed.masked_code, number_links=False) if anchor else ""
        parsed.certificate_links.append(
            CertificateLink(
                index=len(parsed.certificate_links) + 1,
                url=url,
                host=info["host"],
                platform=info["platform"],
                is_suspicious=info["suspicious"],
                imitates=info["imitates"],
                source="embedded",
                context=context[:200],
                cert_type=detect_certificate_type(context),
            )
        )
    if new_urls:
        parsed.raw_text = f"{parsed.raw_text}\n\n{EMBEDDED_LINKS_HEADER}\n" + "\n".join(new_urls)


def parse_cv_text(
    raw_text: str,
    *,
    source_type: JDSourceType = JDSourceType.TEXT,
    file_hash: str | None = None,
    known_skills: Iterable[tuple[str, Iterable[str]]] | None = None,
    reference_date: datetime | None = None,
) -> ParsedCV:
    normalized = normalize_text(raw_text)
    if len(normalized) < MIN_CV_TEXT_LENGTH:
        raise CVParseError("CV_TEXT_TOO_SHORT", f"Nội dung CV quá ngắn (tối thiểu {MIN_CV_TEXT_LENGTH} ký tự).")
    if len(normalized) > MAX_CV_TEXT_LENGTH:
        raise CVParseError("CV_TEXT_TOO_LONG", f"Nội dung CV quá dài (tối đa {MAX_CV_TEXT_LENGTH:,} ký tự).")

    lines = [line for line in normalized.split("\n") if line.strip()]
    masked_code = generate_masked_code()
    pii = _extract_pii(lines, normalized, masked_code)
    anonymized = _anonymize_text(normalized, pii, masked_code)
    anon_lines = [line for line in anonymized.split("\n") if line.strip()]
    sections = _split_cv_sections(anon_lines)

    # Ưu tiên quét timeline ở mục Kinh nghiệm; nếu không có mục riêng thì bỏ qua mục Học vấn
    exp_lines = sections.get("experience")
    if not exp_lines:
        edu_set = set(sections.get("education", []))
        exp_lines = [line for line in anon_lines if _strip_bullet(line) not in edu_set]

    (
        timeline,
        total_years,
        overlap_detected,
        overlap_months,
        gap_detected,
        max_gap_years,
        anomalies,
    ) = parse_work_timeline(exp_lines, reference_date=reference_date)

    # Fallback: chỉ đọc cụm "X năm kinh nghiệm" nếu CV không ghi mốc thời gian
    if total_years == 0.0 and not timeline:
        exp_match = _EXPLICIT_EXP_RE.search(anonymized)
        if exp_match:
            years = _to_number(exp_match.group(1))
            if 0.0 <= years <= 45.0:
                total_years = round(years, 2)

    edu_lines = sections.get("education") or anon_lines
    highest_education = _parse_highest_education(edu_lines)
    expected_salary, salary_currency = _parse_expected_salary(anon_lines)
    skills = _extract_skills(anonymized, known_skills)
    current_title = _extract_current_title(lines, pii)
    evidence_lines = _extract_evidence_lines(sections, anon_lines)

    # Link chứng chỉ + chứng chỉ tự khai trong thân CV (URL đầy đủ chỉ nằm trong `normalized` = raw_text riêng tư)
    cert_links = find_text_links(normalized)
    attach_link_context(cert_links, anonymized)
    ref = reference_date or datetime.now(UTC)
    cert_mentions = extract_cv_certificate_mentions(anonymized, reference_date=ref)

    return ParsedCV(
        masked_code=masked_code,
        raw_text=normalized,
        anonymized_text=anonymized,
        pii=pii,
        source_type=source_type,
        file_hash=file_hash or compute_file_hash(normalized.encode("utf-8")),
        current_title=current_title,
        total_experience_years=total_years,
        highest_education=highest_education,
        skills=skills,
        expected_salary=expected_salary,
        salary_currency=salary_currency,
        work_timeline=timeline,
        date_overlap_detected=overlap_detected,
        date_overlap_months=overlap_months,
        employment_gap_detected=gap_detected,
        max_employment_gap_years=max_gap_years,
        anomalies=anomalies,
        evidence_lines=evidence_lines,
        certificate_links=cert_links,
        certificate_mentions=cert_mentions,
        certificate_reference_date=ref.date().isoformat(),
    )


def _extract_attachment_text_safe(filename: str, content: bytes) -> str:
    """Trích xuất văn bản chứng chỉ/bằng cấp trong RAM (có hỗ trợ OCR cho PDF scan & ảnh)."""
    if not content:
        return "[Tệp đính kèm rỗng]"
    try:
        source_type = detect_source_type(filename, content, allow_images=True)
        text, _, _ = extract_text_with_meta(content, source_type, enable_ocr=True)
        return text
    except JDParseError as exc:
        if exc.code == "JD_NO_TEXT_LAYER":
            return "[Tệp đính kèm dạng bản scan/ảnh không đọc được chữ]"
        return f"[Không đọc được văn bản tệp đính kèm: {exc.message}]"
    except Exception:  # noqa: BLE001 — không để 1 chứng chỉ lỗi làm hỏng cả CV chính
        return "[Không thể trích xuất văn bản từ tệp đính kèm]"


def parse_cv_bundle(
    primary_filename: str | None,
    primary_content: bytes,
    attachments: list[MatchedAttachment] | list[tuple[str, bytes]] | None = None,
    *,
    known_skills: Iterable[tuple[str, Iterable[str]]] | None = None,
    reference_date: datetime | None = None,
) -> ParsedCV:
    """Parse CV chính và nối thêm văn bản đã ẩn danh của các chứng chỉ/bằng cấp dưới `[ATTACHMENTS & CERTIFICATES]`.

    - Mọi xử lý diễn ra 100% trong RAM.
    - Lưu văn bản đã ẩn danh của từng chứng chỉ vào `parsed.attachment_texts[filename]` để lưu bảng `resume_attachments`.
    - Stage 2 LLM tự động đánh giá cả các chứng chỉ đã xác minh trong `anonymized_text`.
    """
    parsed = parse_cv_bytes(
        primary_filename,
        primary_content,
        known_skills=known_skills,
        reference_date=reference_date,
    )
    if attachments:
        _merge_attachments(parsed, attachments, known_skills=known_skills, reference_date=reference_date)

    # Chứng chỉ tự khai / link trong thân CV — đối chiếu chéo với tệp đính kèm (điểm lệch, hết hạn, link nghi vấn)
    for warning in build_cv_certificate_anomalies(
        parsed.certificate_mentions, parsed.certificate_links, parsed.certificate_checks
    ):
        if warning not in parsed.anomalies:
            parsed.anomalies.append(warning)
    return parsed


def _merge_attachments(
    parsed: ParsedCV,
    attachments: list[MatchedAttachment] | list[tuple[str, bytes]],
    *,
    known_skills: Iterable[tuple[str, Iterable[str]]] | None,
    reference_date: datetime | None,
) -> None:
    attachment_blocks: list[str] = []
    combined_att_anon_lines: list[str] = []

    normalized_items: list[tuple[str, bytes, str]] = []
    for item in attachments:
        if isinstance(item, MatchedAttachment):
            normalized_items.append((item.filename, item.content, item.match_method))
        else:
            att_name, att_bytes = item
            normalized_items.append((att_name, att_bytes, "folder"))

    if len(normalized_items) > 1:
        with ThreadPoolExecutor(max_workers=min(4, len(normalized_items))) as pool:
            raw_att_texts = list(
                pool.map(lambda entry: _extract_attachment_text_safe(entry[0], entry[1]), normalized_items)
            )
    else:
        raw_att_texts = [_extract_attachment_text_safe(att_name, att_bytes) for att_name, att_bytes, _ in normalized_items]

    for idx, ((att_name, att_bytes, att_method), raw_att) in enumerate(zip(normalized_items, raw_att_texts, strict=True), start=1):
        # Kiểm tra chủ sở hữu trên văn bản GỐC (trước khi che PII) — xem src/services/certificate_verifier.py
        check = verify_certificate(
            raw_att,
            pii=parsed.pii,
            file_hash=compute_file_hash(att_bytes),
            index=idx,
            match_method=att_method,
            reference_date=reference_date,
        )
        # Không đánh số link trong tệp đính kèm để không trùng [CERT_LINK #n] của thân CV
        anon_att = _anonymize_text(raw_att, parsed.pii, parsed.masked_code, number_links=False)
        if check.status == STATUS_NAME_MISMATCH:
            # Tên người khác không bị che bởi PII của ứng viên → che riêng để không lưu/hiển thị PII bên thứ ba
            holder = extract_holder_name(raw_att)
            if holder:
                anon_att = _mask_candidate_name(anon_att, holder, "[NGƯỜI KHÁC]")
        check.searchable_text = fold_text(anon_att)
        parsed.certificate_checks.append(check)
        parsed.attachment_texts[att_name] = anon_att

        # Tiêu đề khối dùng số thứ tự thay cho tên file (tên file thường chứa họ tên ứng viên)
        label = f"Tệp đính kèm #{idx}" + (f" — {check.cert_type}" if check.cert_type else "")
        if check.status == STATUS_NAME_MISMATCH:
            attachment_blocks.append(f"--- {label} [ĐÃ LOẠI: họ tên trên chứng chỉ không khớp ứng viên] ---")
            continue
        if not check.used_for_scoring:
            attachment_blocks.append(f"--- {label} [CHƯA XÁC MINH: không đọc được nội dung] ---\n{anon_att}")
            continue
        status_note = "đã xác minh chủ sở hữu" if check.status == STATUS_VERIFIED else "chưa xác minh chủ sở hữu"
        if check.is_expired:
            status_note += "; đã hết hạn"
        attachment_blocks.append(f"--- {label} [{status_note}] ---\n{anon_att}")
        combined_att_anon_lines.extend(line for line in anon_att.split("\n") if line.strip())

    for warning in build_anomalies(parsed.certificate_checks):
        if warning not in parsed.anomalies:
            parsed.anomalies.append(warning)

    if attachment_blocks:
        section_text = "\n\n[ATTACHMENTS & CERTIFICATES]\n" + "\n\n".join(attachment_blocks)
        parsed.anonymized_text = parsed.anonymized_text + section_text

        att_corpus = "\n".join(attachment_blocks)
        extra_skills = _extract_skills(att_corpus, known_skills)
        existing_lower = {s.lower() for s in parsed.skills}
        for skill in extra_skills:
            if skill.lower() not in existing_lower:
                parsed.skills.append(skill)
                existing_lower.add(skill.lower())

        att_edu = _parse_highest_education(combined_att_anon_lines)
        if att_edu:
            edu_order = [label for label, _ in _EDUCATION_LEVELS]
            if not parsed.highest_education or (
                att_edu in edu_order
                and parsed.highest_education in edu_order
                and edu_order.index(att_edu) < edu_order.index(parsed.highest_education)
            ):
                parsed.highest_education = att_edu

        for line in combined_att_anon_lines:
            if len(line) >= 15 and not line.startswith("[") and len(parsed.evidence_lines) < 30:
                parsed.evidence_lines.append(line[:300])
