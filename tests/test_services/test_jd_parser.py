"""Unit test JD parser (UC-02) — thuần Python, không cần DB / LLM."""

import io
import zipfile

import pytest

from src.models.campaign import JDSourceType, ScoringMode
from src.models.job import EmploymentType, JobLevel
from src.services.jd_parser import (
    JDParseError,
    detect_source_type,
    extract_text,
    normalize_text,
    parse_jd_text,
)
from src.services.scoring_modes import apply_scoring_mode, get_profile

VI_JD = """Vị trí: Senior Backend Engineer (Python)
Phòng ban: Công nghệ
Địa điểm làm việc: Hà Nội
Mức lương: 30.000.000 - 45.000.000 VND

Mô tả công việc:
- Thiết kế và phát triển API với FastAPI.
- Lead the team review code.

Yêu cầu:
- Tối thiểu 3 năm kinh nghiệm phát triển backend.
- Thành thạo Python, PostgreSQL, Docker.
- Tốt nghiệp Đại học chuyên ngành CNTT.

Ưu tiên:
- Có kinh nghiệm với Kubernetes, AWS.

Quyền lợi:
- Được học Tiếng Anh miễn phí.
- Lương tháng 13.
"""

EN_OJT_JD = """Data Analyst Intern
We are looking for final-year students. No experience required.
Requirements:
* Basic SQL and Excel
* Familiar with Python (Pandas)
Nice to have:
* Power BI
Salary: $300 - $500 per month
Part-time, 6 months internship.
"""


def _make_docx(paragraphs: list[str]) -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", xml)
    return buf.getvalue()


class TestParseVietnameseJD:
    def setup_method(self):
        self.parsed = parse_jd_text(VI_JD)

    def test_fields(self):
        p = self.parsed
        assert p.title == "Senior Backend Engineer (Python)"
        assert p.department == "Công nghệ"
        assert p.location == "Hà Nội"
        assert p.level == JobLevel.SENIOR
        assert p.employment_type == EmploymentType.FULL_TIME

    def test_experience_and_salary_are_deterministic(self):
        assert self.parsed.experience_years_min == 3.0
        assert self.parsed.min_salary == 30_000_000
        assert self.parsed.max_salary == 45_000_000
        assert self.parsed.currency == "VND"

    def test_education(self):
        assert self.parsed.education_level == "Đại học"

    def test_skills_split_mandatory_vs_preferred(self):
        assert {"Python", "PostgreSQL", "Docker", "FastAPI"} <= set(self.parsed.mandatory_skills)
        assert {"Kubernetes", "AWS"} <= set(self.parsed.preferred_skills)
        assert "Kubernetes" not in self.parsed.mandatory_skills

    def test_benefits_not_counted_as_skills(self):
        all_skills = self.parsed.mandatory_skills + self.parsed.preferred_skills
        assert "English" not in all_skills

    def test_sections(self):
        assert any("FastAPI" in line for line in self.parsed.responsibilities)
        assert any("3 năm" in line for line in self.parsed.requirements)
        assert self.parsed.benefits

    def test_level_not_taken_from_description(self):
        # "Lead the team" trong mô tả không được biến job thành level Lead.
        assert self.parsed.level != JobLevel.LEAD


class TestParseEnglishOJT:
    def setup_method(self):
        self.parsed = parse_jd_text(EN_OJT_JD)

    def test_intern_level_and_zero_experience(self):
        assert self.parsed.level == JobLevel.INTERN
        assert self.parsed.experience_years_min == 0.0

    def test_usd_salary(self):
        assert (self.parsed.min_salary, self.parsed.max_salary, self.parsed.currency) == (300, 500, "USD")

    def test_part_time(self):
        assert self.parsed.employment_type == EmploymentType.PART_TIME

    def test_skills(self):
        assert {"SQL", "Excel", "Python", "Pandas"} <= set(self.parsed.mandatory_skills)
        assert self.parsed.preferred_skills == ["Power BI"]


@pytest.mark.parametrize(
    ("line", "expected_min", "expected_max"),
    [
        ("Yêu cầu 2-4 năm kinh nghiệm", 2.0, 4.0),
        ("Kinh nghiệm: từ 1 đến 3 năm", 1.0, 3.0),
        ("At least 5+ years of experience", 5.0, None),
        ("Có kinh nghiệm 1.5 năm trở lên", 1.5, None),
    ],
)
def test_experience_patterns(line, expected_min, expected_max):
    parsed = parse_jd_text(f"Backend Developer\nYêu cầu:\n- {line}\n- Python, SQL thành thạo cho dự án lớn")
    assert parsed.experience_years_min == expected_min
    assert parsed.experience_years_max == expected_max


@pytest.mark.parametrize(
    ("line", "low", "high"),
    [
        ("Mức lương: 15 - 20 triệu", 15_000_000, 20_000_000),
        ("Salary: 1,000 - 2,000 USD", 1_000, 2_000),
        ("Thu nhập: Thỏa thuận", None, None),
    ],
)
def test_salary_patterns(line, low, high):
    parsed = parse_jd_text(f"Backend Developer\n{line}\nYêu cầu:\n- Python, SQL thành thạo, có tư duy tốt")
    assert parsed.min_salary == low
    assert parsed.max_salary == high


def test_skill_word_boundaries():
    parsed = parse_jd_text("Frontend Developer\nYêu cầu:\n- HTML, CSS, JavaScript, C++ và C#\n- Excellent attitude")
    assert "Java" not in parsed.mandatory_skills  # không khớp trong "JavaScript"
    assert "Excel" not in parsed.mandatory_skills  # không khớp trong "Excellent"
    assert "Machine Learning" not in parsed.mandatory_skills  # alias "ML" không khớp trong "HTML"
    assert {"JavaScript", "C++", "C#"} <= set(parsed.mandatory_skills)


def test_db_skills_and_aliases_are_used():
    parsed = parse_jd_text(
        "Kế toán viên\nYêu cầu:\n- Có kinh nghiệm Đối soát chứng từ 2 năm\n- Thành thạo Excel",
        known_skills=[("Financial Reconciliation", ["Đối soát chứng từ"])],
    )
    assert "Financial Reconciliation" in parsed.mandatory_skills


def test_warnings_when_info_missing():
    parsed = parse_jd_text("Nhân viên văn phòng\nLàm việc tại công ty, giờ hành chính, môi trường thân thiện.")
    assert any("kinh nghiệm" in w for w in parsed.warnings)
    assert any("kỹ năng" in w for w in parsed.warnings)


def test_text_too_short():
    with pytest.raises(JDParseError) as exc:
        parse_jd_text("Python dev")
    assert exc.value.code == "JD_TEXT_TOO_SHORT"


class TestFileExtraction:
    def test_detect_by_magic_bytes_not_extension(self):
        assert detect_source_type("jd.txt", b"%PDF-1.7 ...") == JDSourceType.PDF
        assert detect_source_type("jd.docx", _make_docx(["x"])) == JDSourceType.DOCX
        assert detect_source_type("jd.txt", "Xin chào".encode()) == JDSourceType.TEXT

    def test_reject_unsupported(self):
        with pytest.raises(JDParseError) as exc:
            detect_source_type("jd.doc", b"\xd0\xcf\x11\xe0legacy")
        assert exc.value.code == "UNSUPPORTED_JD_FORMAT"
        with pytest.raises(JDParseError):
            detect_source_type("photo.png", b"\x89PNG\r\n")

    def test_docx_extraction(self):
        content = _make_docx(["Vị trí: Kế toán tổng hợp", "Yêu cầu:", "Thành thạo Excel"])
        text = extract_text(content, JDSourceType.DOCX)
        assert text.splitlines() == ["Vị trí: Kế toán tổng hợp", "Yêu cầu:", "Thành thạo Excel"]

    def test_corrupted_docx(self):
        with pytest.raises(JDParseError) as exc:
            extract_text(b"PK\x03\x04garbage", JDSourceType.DOCX)
        assert exc.value.code == "CORRUPTED_JD_FILE"

    def test_text_decoding_with_bom(self):
        assert extract_text("\ufeffTiếng Việt".encode(), JDSourceType.TEXT) == "Tiếng Việt"

    def test_pdf_extraction(self):
        pymupdf = pytest.importorskip("pymupdf")
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Backend Developer - Requirements: Python, SQL, 3 years experience")
        content = doc.tobytes()
        doc.close()
        text = extract_text(content, JDSourceType.PDF)
        assert "Python" in text

    def test_pdf_without_text_layer(self):
        pymupdf = pytest.importorskip("pymupdf")
        doc = pymupdf.open()
        doc.new_page()
        content = doc.tobytes()
        doc.close()
        with pytest.raises(JDParseError) as exc:
            extract_text(content, JDSourceType.PDF)
        assert exc.value.code == "JD_NO_TEXT_LAYER"


def test_normalize_text_collapses_blank_lines():
    assert normalize_text("a\r\n\r\n\r\n  b \t c") == "a\n\nb c"


class TestScoringModes:
    def test_weights_sum_to_one(self):
        for mode in ScoringMode:
            assert sum(get_profile(mode).weights.values()) == pytest.approx(1.0)

    def test_ojt_disables_experience_filter(self):
        criteria, weights = apply_scoring_mode({"mandatory_skills": ["SQL"]}, ScoringMode.OJT)
        assert criteria["scoring_mode"] == "ojt"
        assert criteria["experience_is_hard_filter"] is False
        assert weights["experience_weight"] < weights["education_weight"]

    def test_apply_does_not_mutate_input(self):
        original = {"a": 1}
        apply_scoring_mode(original, ScoringMode.EXPERIENCED)
        assert original == {"a": 1}


class TestRound1CriteriaRules:
    """Nhóm Kinh nghiệm (tháng) + Học vấn & Chứng chỉ ở tầng rule-based (fallback khi không có AI)."""

    JD = """Thực tập sinh Backend
Yêu cầu:
- Sinh viên năm cuối ngành CNTT, GPA từ 3.0/4
- Có ít nhất 6 tháng kinh nghiệm Python
- IELTS 6.5 hoặc TOEIC 750
Ưu tiên:
- Có chứng chỉ JLPT N3
Quyền lợi:
- Lương tháng 13, hỗ trợ thi IELTS
"""

    def test_experience_months_gpa_certificates(self):
        parsed = parse_jd_text(self.JD)
        assert parsed.experience_years_min == 0.5
        assert (parsed.min_gpa, parsed.gpa_scale) == (3.0, 4.0)
        certs = {c["name"]: c for c in parsed.certificates}
        assert certs["IELTS"]["min_score"] == 6.5
        assert certs["TOEIC"]["min_score"] == 750
        assert certs["JLPT N3"]["is_mandatory"] is False

    def test_benefit_lines_not_treated_as_requirements(self):
        jd = self.JD.replace("- IELTS 6.5 hoặc TOEIC 750\n", "")
        names = [c["name"] for c in parse_jd_text(jd).certificates]
        assert "IELTS" not in names  # chỉ xuất hiện trong "hỗ trợ thi IELTS"

    def test_year_and_month_combined(self):
        from src.services.jd_parser import parse_experience_text

        assert parse_experience_text("1 năm 6 tháng kinh nghiệm backend") == (1.5, None)

    def test_gpa_scale_inferred(self):
        from src.services.jd_parser import parse_gpa_text

        assert parse_gpa_text("điểm trung bình tích luỹ tối thiểu 7.0") == (7.0, 10.0)
        assert parse_gpa_text("GPA >= 2.8") == (2.8, 4.0)

    def test_certificate_line_for_recruiter_edit(self):
        from src.services.jd_parser import parse_certificate_line

        assert parse_certificate_line("TOEIC 700 trở lên")["min_score"] == 700
        assert parse_certificate_line("AWS Solutions Architect")["min_score"] is None

    def test_salary_range_with_13th_month_bonus(self):
        from src.services.jd_parser import parse_salary_text

        assert parse_salary_text("Lương 15 - 25 triệu, thưởng dự án, lương tháng 13") == (15_000_000, 25_000_000, "VND")
