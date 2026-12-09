"""Unit tests cho Dual-Engine Hybrid Batch CV Screening Pipeline (Stage 1 Hard Gate + Stage 2 Async LLM)."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from src.main import app
from src.models.campaign import ScoringMode
from src.models.screening import AIVerdict, ScreeningStage
from src.services.cv_parser import (
    group_flat_files_into_bundles,
    parse_cv_bundle,
    parse_cv_bytes,
    parse_cv_text,
    unpack_cv_zip,
    unpack_cv_zip_bundles,
)
from src.services.scoring_modes import SCORING_MODES
from src.services.screening_service import CandidateEvaluationLLM, evaluate_candidate


def _make_target_job(
    *,
    mode: ScoringMode = ScoringMode.EXPERIENCED,
    min_exp: float = 3.0,
    max_salary: float | None = 40_000_000,
    currency: str = "VND",
    education: str | None = "Đại học",
    mandatory_skills: list[str] | None = None,
    preferred_skills: list[str] | None = None,
):
    profile = SCORING_MODES[mode]
    return SimpleNamespace(
        title="Senior Backend Python Engineer",
        department="Engineering",
        experience_years_min=min_exp,
        max_salary=max_salary,
        currency=currency,
        education_level=education,
        weights=dict(profile.weights),
        parsed_criteria={
            "scoring_mode": mode.value,
            "experience_is_hard_filter": profile.experience_is_hard_filter,
            "mandatory_skills": mandatory_skills if mandatory_skills is not None else ["Python", "FastAPI", "PostgreSQL"],
            "preferred_skills": preferred_skills if preferred_skills is not None else ["Docker", "Redis"],
            "responsibilities": [
                "Thiết kế và phát triển REST API hiệu năng cao với Python và FastAPI",
                "Tối ưu truy vấn cơ sở dữ liệu PostgreSQL và triển khai hệ thống với Docker",
            ],
            "requirements": [
                "Thành thạo Python, FastAPI, PostgreSQL",
                "Kinh nghiệm xây dựng microservices và xử lý dữ liệu lớn",
            ],
        },
    )


def test_cv_parser_pii_anonymization_and_interval_union():
    """Kiểm tra ẩn danh PII và tính toán số năm KN thuần Python (hợp nhất khoảng giao nhau)."""
    cv_text = """
    Họ và tên: Nguyễn Văn An
    Email: nguyenvanan@example.com
    SĐT: 0912 345 678
    Địa chỉ: Quận 1, TP. Hồ Chí Minh
    LinkedIn: https://linkedin.com/in/nguyenvanan
    Vị trí ứng tuyển: Senior Python Backend Engineer
    Mức lương mong muốn: 35 triệu VND

    Học vấn:
    - Đại học Bách Khoa TP.HCM (2015 - 2019), Cử nhân Công nghệ thông tin

    Kinh nghiệm làm việc:
    - Công ty A | Backend Engineer (01/2020 - 12/2021)
      Phát triển REST API bằng Python, FastAPI, PostgreSQL và Docker.
    - Công ty B | Senior Backend Engineer (01/2022 - 12/2024)
      Xây dựng hệ thống microservices với Python, FastAPI, PostgreSQL, Redis.
    """
    ref = datetime(2025, 1, 1, tzinfo=UTC)
    parsed = parse_cv_text(cv_text, reference_date=ref)

    assert parsed.masked_code.startswith("CAND-")
    assert parsed.pii.full_name == "Nguyễn Văn An"
    assert parsed.pii.email == "nguyenvanan@example.com"
    assert parsed.pii.phone == "0912345678"
    assert "nguyenvanan@example.com" not in parsed.anonymized_text
    assert "0912 345 678" not in parsed.anonymized_text
    assert "Nguyễn Văn An" not in parsed.anonymized_text
    assert "[EMAIL]" in parsed.anonymized_text
    assert "[PHONE]" in parsed.anonymized_text

    # 24 tháng + 36 tháng = 60 tháng = 5.0 năm
    assert parsed.total_experience_years == 5.0
    assert parsed.date_overlap_detected is False
    assert parsed.employment_gap_detected is False
    assert parsed.highest_education == "Đại học"
    assert parsed.expected_salary == 35_000_000.0
    assert {"Python", "FastAPI", "PostgreSQL"}.issubset(set(parsed.skills))


def test_cv_parser_detects_overlap_and_employment_gap():
    """Phát hiện chồng lấn thời gian (> 3 tháng) và khoảng trống việc làm (> 1.5 năm)."""
    cv_text = """
    Trần Minh B
    Email: tranminhb@example.com

    Kinh nghiệm làm việc:
    - Công ty X (01/2018 - 12/2019): Backend Developer Python SQL
    - Công ty Y (06/2019 - 06/2020): Part-time Engineer Python
    - Công ty Z (03/2022 - 03/2024): Senior Engineer Python FastAPI
    """
    parsed = parse_cv_text(cv_text, reference_date=datetime(2025, 1, 1, tzinfo=UTC))

    assert parsed.date_overlap_detected is True
    assert parsed.date_overlap_months == 7
    assert parsed.employment_gap_detected is True
    assert parsed.max_employment_gap_years >= 1.6
    # Hợp nhất: 30 tháng + 25 tháng = 55 tháng = 4.58 năm
    assert parsed.total_experience_years == 4.58
    assert len(parsed.anomalies) == 2


@pytest.mark.asyncio
async def test_stage1_knockout_short_circuits_without_invoking_llm():
    """Stage 1 FAIL phải short-circuit ngay: KHÔNG gọi LLM, 0 token, 0 điểm, verdict=NOT_FIT."""
    job = _make_target_job(mode=ScoringMode.EXPERIENCED, min_exp=4.0, max_salary=30_000_000)
    cv_text = """
    Họ và tên: Phạm Văn D
    Email: phamvand@example.com
    Mức lương mong muốn: 50 triệu VND

    Kinh nghiệm làm việc:
    - Công ty ABC (01/2023 - 12/2023): Designer dùng Figma và Excel
    - Công ty DEF (06/2023 - 06/2024): Freelance UI Designer (chồng lấn 7 tháng)
    """
    parsed = parse_cv_text(cv_text, reference_date=datetime(2025, 1, 1, tzinfo=UTC))

    llm_calls = 0

    async def spy_llm(*_args, **_kwargs):
        nonlocal llm_calls
        llm_calls += 1
        raise AssertionError("LLM MUST NOT be invoked when Stage 1 knockout fails!")

    res = await evaluate_candidate(parsed, job, llm_evaluator=spy_llm)

    assert llm_calls == 0
    assert res.knockout_passed is False
    # 3 lý do loại cứng: thiếu năm KN, vượt lương trần, thiếu sạch mandatory skills
    # (chồng lấn thời gian chỉ còn là cảnh báo trong flags, không loại cứng tại Stage 1)
    assert len(res.knockout_reasons) == 3
    assert res.flags["date_overlap_detected"] is True
    assert res.skill_score == 0.0
    assert res.experience_score == 0.0
    assert res.education_score == 0.0
    assert res.domain_score == 0.0
    assert res.overall_score == 0.0
    assert res.verdict == AIVerdict.NOT_FIT
    assert res.stage == ScreeningStage.REJECTED
    assert res.is_rejected is True
    assert res.token_usage["total_tokens"] == 0
    assert res.score_breakdown["evaluation_engine"] == "stage1_short_circuit"


@pytest.mark.asyncio
async def test_stage2_hybrid_llm_scoring_and_python_weighted_aggregation():
    """Stage 1 PASS -> gọi LLM nhận CandidateEvaluationLLM -> Python tự tính overall_score theo trọng số."""
    cv_text = """
    Họ và tên: Lê Hoàng C
    Email: lehoangc@example.com
    Mức lương mong muốn: 32 triệu VND

    Học vấn:
    - Đại học Công nghệ, Cử nhân Khoa học Máy tính

    Kinh nghiệm làm việc:
    - Công ty Tech (01/2021 - 12/2024): Senior Backend Python Engineer
      Thiết kế và phát triển REST API hiệu năng cao với Python, FastAPI, PostgreSQL, Docker và Redis.
    """
    parsed = parse_cv_text(cv_text, reference_date=datetime(2025, 1, 1, tzinfo=UTC))
    job = _make_target_job(mode=ScoringMode.EXPERIENCED, min_exp=3.0, max_salary=40_000_000)

    llm_calls = 0

    async def fake_llm(cv, *_args):
        nonlocal llm_calls
        llm_calls += 1
        # Đảm bảo CV gửi vào LLM đã bị ẩn danh PII
        assert "lehoangc@example.com" not in cv.anonymized_text
        return (
            CandidateEvaluationLLM(
                skill_score=95.0,
                experience_score=88.0,
                education_score=90.0,
                domain_score=82.0,
                matched_mandatory_skills=["Python", "FastAPI", "PostgreSQL"],
                missing_mandatory_skills=[],
                evidence_quotes=[
                    "Thiết kế và phát triển REST API hiệu năng cao với Python, FastAPI, PostgreSQL, Docker và Redis."
                ],
                ai_rationale="Ứng viên có 4 năm kinh nghiệm Python/FastAPI rất sát với yêu cầu vị trí Senior Backend.",
            ),
            {
                "model": "gpt-4o-mini",
                "prompt_tokens": 420,
                "completion_tokens": 110,
                "total_tokens": 530,
                "estimated_cost_usd": 0.000129,
            },
        )

    res = await evaluate_candidate(parsed, job, llm_evaluator=fake_llm)

    assert llm_calls == 1
    assert res.knockout_passed is True
    assert res.score_breakdown["evaluation_engine"] == "hybrid_llm"
    assert res.token_usage["total_tokens"] == 530

    # Kiểm chứng phép tính trọng số 100% Python: 0.40*95 + 0.30*88 + 0.15*90 + 0.15*82 = 38 + 26.4 + 13.5 + 12.3 = 90.2
    assert res.overall_score == 90.2
    assert res.verdict == AIVerdict.STRONG_MATCH
    assert res.is_rejected is False
    assert "Dẫn chứng từ CV:" in res.ai_rationale


@pytest.mark.asyncio
async def test_stage2_ojt_mode_and_resilient_fallback_when_llm_fails():
    """Mode OJT bỏ qua hard filter năm KN; nếu LLM lỗi vẫn fallback an toàn không crash batch."""
    job = _make_target_job(
        mode=ScoringMode.OJT,
        min_exp=1.0,
        max_salary=10_000_000,
        mandatory_skills=["Python", "SQL"],
        preferred_skills=["FastAPI"],
    )
    cv_text = """
    Họ và tên: Sinh Viên E
    Email: sinhviene@example.com
    Học vấn: Đại học Bách Khoa - Sinh viên năm cuối CNTT
    Dự án cá nhân:
    - Xây dựng REST API quản lý sinh viên bằng Python, FastAPI và SQL.
    - Tối ưu truy vấn cơ sở dữ liệu và triển khai hệ thống microservices.
    """
    parsed = parse_cv_text(cv_text, reference_date=datetime(2025, 1, 1, tzinfo=UTC))
    assert parsed.total_experience_years == 0.0

    async def failing_llm(*_args, **_kwargs):
        raise RuntimeError("Simulated OpenAI timeout")

    res = await evaluate_candidate(parsed, job, llm_evaluator=failing_llm)

    assert res.knockout_passed is True
    assert res.score_breakdown["evaluation_engine"] == "deterministic_fallback"
    assert res.verdict in (AIVerdict.STRONG_MATCH, AIVerdict.POTENTIAL_MATCH)
    assert res.is_rejected is False


def test_unpack_cv_zip_and_parse_bytes():
    """Kiểm tra giải nén batch ZIP (lọc bỏ __MACOSX và file không hỗ trợ)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("__MACOSX/._cv1.txt", b"junk")
        zf.writestr("notes.exe", b"MZ\x90\x00")
        zf.writestr(
            "batch/cv1.txt",
            b"Nguyen Van A\nEmail: a@test.com\nKinh nghiem:\n01/2021 - 12/2023 Python FastAPI PostgreSQL",
        )

    files = unpack_cv_zip(buf.getvalue())
    assert len(files) == 1
    assert files[0][0] == "cv1.txt"

    parsed = parse_cv_bytes(files[0][0], files[0][1])
    assert "Python" in parsed.skills
    assert parsed.total_experience_years == 3.0


def test_screening_routes_registered_on_fastapi_app():
    """Đảm bảo đủ các endpoint screening & async batch status đã được mount vào FastAPI app và sinh OpenAPI hợp lệ."""
    paths = set(app.openapi()["paths"].keys())
    assert "/api/campaigns/{target_id}/resumes/batch" in paths
    assert "/api/campaigns/{target_id}/resumes/batches" in paths
    assert "/api/campaigns/{target_id}/resumes/batches/{batch_id}" in paths
    assert "/api/campaigns/{target_id}/screenings" in paths
    assert "/api/campaigns/{target_id}/screenings/{screening_id}" in paths
    assert "/api/campaigns/{target_id}/screenings/{screening_id}/shortlist" in paths


def test_flat_batch_matches_certificates_to_cvs_by_pii_and_filename():
    """Batch phẳng có cả CV lẫn chứng chỉ: tự ghép đúng chứng chỉ vào CV theo Email, SĐT, Họ tên trong nội dung & tên file."""
    raw_files: list[tuple[str, bytes]] = [
        (
            "CV_NguyenVanA.txt",
            (
                "Họ và tên: Nguyễn Văn An\nEmail: nguyenvanan@example.com\nSĐT: 0912345678\n"
                "Kinh nghiệm làm việc:\n- 01/2021 - 12/2024: Backend Engineer dùng Python, FastAPI, PostgreSQL."
            ).encode(),
        ),
        (
            "CV_TranThiB.txt",
            (
                "Họ và tên: Trần Thị Bình\nEmail: tranthibinh@example.com\nSĐT: 0987654321\n"
                "Kinh nghiệm làm việc:\n- 01/2022 - 12/2024: Java Spring Boot Developer."
            ).encode(),
        ),
        # 1. Không có tên trong tên file -> khớp bằng Họ tên không dấu bên trong nội dung chứng chỉ (`pii_name`)
        (
            "AWS_Solutions_Architect_Cert.txt",
            b"Certificate of Achievement awarded to NGUYEN VAN AN for passing AWS Certified Solutions Architect.",
        ),
        # 2. Không có tên trong tên file -> khớp bằng Email PII bên trong chứng chỉ (`pii_email`)
        (
            "TOEIC_Certificate.txt",
            b"Score Report TOEIC 850. Candidate Email: nguyenvanan@example.com.",
        ),
        # 3. Chứng chỉ dạng file ảnh scan không có text -> khớp qua tên người trên tên file (`filename_name`)
        (
            "Bang_Dai_Hoc_NguyenVanAn.pdf",
            b"%PDF-1.4\n%%EOF",
        ),
        # 4. Khớp bằng SĐT PII bên trong chứng chỉ (`pii_phone`)
        (
            "IELTS_Certificate.txt",
            b"IELTS Academic Test Report Form Band 7.5. Contact: 0987 654 321.",
        ),
        # 5. Chứng chỉ mồ côi không khớp CV nào trong batch
        (
            "AWS_Certificate_LeVanX.txt",
            b"AWS Certified Developer awarded to Le Van X.",
        ),
    ]

    bundles, unmatched = group_flat_files_into_bundles(raw_files)

    assert len(bundles) == 2
    assert [name for name, _ in unmatched] == ["AWS_Certificate_LeVanX.txt"]

    bundle_a = next(b for b in bundles if b.primary_file[0] == "CV_NguyenVanA.txt")
    att_map_a = {att.filename: att.match_method for att in bundle_a.attachments}
    assert att_map_a == {
        "AWS_Solutions_Architect_Cert.txt": "pii_name",
        "TOEIC_Certificate.txt": "pii_email",
        "Bang_Dai_Hoc_NguyenVanAn.pdf": "filename_name",
    }

    bundle_b = next(b for b in bundles if b.primary_file[0] == "CV_TranThiB.txt")
    att_map_b = {att.filename: att.match_method for att in bundle_b.attachments}
    assert att_map_b == {"IELTS_Certificate.txt": "pii_phone"}

    # Parse bundle A -> nối [ATTACHMENTS & CERTIFICATES], che PII, bổ sung kỹ năng AWS
    parsed_a = parse_cv_bundle(
        bundle_a.primary_file[0],
        bundle_a.primary_file[1],
        bundle_a.attachments,
        reference_date=datetime(2025, 1, 1, tzinfo=UTC),
    )
    assert "[ATTACHMENTS & CERTIFICATES]" in parsed_a.anonymized_text
    assert "nguyenvanan@example.com" not in parsed_a.anonymized_text
    assert "AWS" in parsed_a.skills
    assert "AWS_Solutions_Architect_Cert.txt" in parsed_a.attachment_texts


def test_folder_zip_bundles_preserve_folder_match_method():
    """ZIP chia thư mục ứng viên vẫn hoạt động chuẩn với match_method='folder'."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "batch/Candidate_A/CV_A.txt",
            b"Nguyen Van A\nEmail: a@test.com\nKinh nghiem:\n- 01/2021 - 12/2024: Python FastAPI",
        )
        zf.writestr("batch/Candidate_A/AWS_Cert.txt", b"AWS Certified Solutions Architect")

    bundles, unmatched = unpack_cv_zip_bundles(buf.getvalue())
    assert len(bundles) == 1
    assert unmatched == []
    assert bundles[0].primary_file[0] == "CV_A.txt"
    assert len(bundles[0].attachments) == 1
    assert bundles[0].attachments[0].filename == "AWS_Cert.txt"
    assert bundles[0].attachments[0].match_method == "folder"


@pytest.mark.asyncio
async def test_date_overlap_is_warning_not_hard_knockout():
    """Chồng lấn thời gian (> 3 tháng) chỉ là warning flag cho Stage 2 AI đánh giá, KHÔNG loại cứng ở Stage 1."""
    job = _make_target_job(mode=ScoringMode.EXPERIENCED, min_exp=2.0, max_salary=40_000_000)
    cv_text = """
    Họ và tên: Nguyễn Minh F
    Email: nguyenminhf@example.com
    Mức lương mong muốn: 30 triệu VND

    Kinh nghiệm làm việc:
    - Công ty A (01/2021 - 12/2024): Backend Engineer Python, FastAPI, PostgreSQL
    - Dự án Freelance B (06/2023 - 12/2023): Part-time Developer Python, Docker (chồng lấn 7 tháng)
    """
    parsed = parse_cv_text(cv_text, reference_date=datetime(2025, 1, 1, tzinfo=UTC))
    assert parsed.date_overlap_detected is True
    assert parsed.date_overlap_months == 7

    llm_calls = 0

    async def fake_llm(cv, *_args):
        nonlocal llm_calls
        llm_calls += 1
        assert cv.date_overlap_detected is True
        return (
            CandidateEvaluationLLM(
                skill_score=90.0,
                experience_score=85.0,
                education_score=80.0,
                domain_score=85.0,
                matched_mandatory_skills=["Python", "FastAPI", "PostgreSQL"],
                missing_mandatory_skills=[],
                evidence_quotes=["Backend Engineer Python, FastAPI, PostgreSQL"],
                ai_rationale="Ứng viên phù hợp tốt; giai đoạn chồng lấn 7 tháng là dự án freelance song song nên hợp lệ.",
            ),
            {
                "model": "gpt-4o-mini",
                "prompt_tokens": 350,
                "completion_tokens": 90,
                "total_tokens": 440,
                "estimated_cost_usd": 0.0001,
            },
        )

    res = await evaluate_candidate(parsed, job, llm_evaluator=fake_llm)

    assert llm_calls == 1
    assert res.knockout_passed is True
    assert res.knockout_reasons == []
    assert res.verdict == AIVerdict.STRONG_MATCH
    assert res.flags["date_overlap_detected"] is True
    assert res.flags["date_overlap_months"] == 7
    assert res.confidence_score < 0.92


def test_two_column_education_dates_excluded_from_work_timeline():
    """CV 2 cột gộp dòng học vấn (FPT University 09.2022 - 08.2026) cùng dự án không bị tính nhầm là chồng lấn."""
    cv_text = """
    NGUYEN THANH TUNG
    Email: tung@example.com

    PROFESSIONAL PROJECTS EDUCATION
    Mobile E-commerce Website FPT University
    9.2024 – 12.2024 09.2022 – 08.2026
    Built backend API with Python, FastAPI, PostgreSQL.

    AI Screening Agent Platform
    01.2026 – 05.2026
    Developed multi-stage screening pipeline with FastAPI and React.
    """
    parsed = parse_cv_text(cv_text, reference_date=datetime(2026, 6, 1, tzinfo=UTC))

    # Niên khóa đại học 09.2022 - 08.2026 (48 tháng) phải bị loại khỏi work_timeline
    assert len(parsed.work_timeline) == 2
    assert parsed.date_overlap_detected is False
    assert parsed.date_overlap_months == 0
    # 4 tháng (9-12/2024) + 5 tháng (1-5/2026) = 9 tháng = 0.75 năm
    assert parsed.total_experience_years == 0.75


def test_group_flat_files_skips_pdf_extraction_when_all_explicit_cv_names(monkeypatch):
    import src.services.cv_parser as cv_parser_mod

    def _forbid_extract(*_args, **_kwargs):
        raise AssertionError("Should not invoke PDF extraction on explicit all-CV flat filenames")

    monkeypatch.setattr(cv_parser_mod, "_safe_extract_text_for_matching", _forbid_extract)
    raw = [
        ("CV_NguyenVanA.pdf", b"%PDF-1.4 dummy-a"),
        ("Resume_TranThiB.docx", b"PK\x03\x04dummy-b"),
    ]
    bundles, unmatched = group_flat_files_into_bundles(raw)
    assert unmatched == []
    assert [b.primary_file[0] for b in bundles] == ["CV_NguyenVanA.pdf", "Resume_TranThiB.docx"]
    assert all(b.attachments == [] for b in bundles)


@pytest.mark.asyncio
async def test_refresh_batch_progress_flushes_before_status_projection():
    import uuid
    from types import SimpleNamespace

    from src.services.screening_worker_service import _refresh_batch_progress

    batch_id = uuid.uuid4()
    job_id = uuid.uuid4()
    batch_obj = SimpleNamespace(
        id=batch_id,
        job_id=job_id,
        status="processing",
        auto_shortlist=False,
        uploaded_by_id=None,
        processed_count=0,
        duplicate_count=0,
        failed_count=0,
        auto_shortlisted_count=0,
    )
    flushed = False

    class FakeScalarList:
        def all(self):
            return []

    class FakeResult:
        def all(self):
            assert flushed, "_refresh_batch_progress must flush item changes before projecting status column"
            return [("processed", None), ("processed", None)]

        def scalars(self):
            return FakeScalarList()

    class FakeDB:
        async def flush(self):
            nonlocal flushed
            flushed = True

        async def get(self, _model, _pk, **_kwargs):
            return batch_obj

        async def execute(self, _stmt):
            return FakeResult()

    await _refresh_batch_progress(FakeDB(), batch_id)
    assert batch_obj.processed_count == 2
    assert batch_obj.status == "completed"


def test_serialize_extraction_batch_resolves_terminal_status_when_all_items_done():
    import uuid
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from src.api.screenings import _serialize_extraction_batch

    now = datetime.now(UTC)
    batch = SimpleNamespace(
        id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        status="processing",
        total_files=2,
        auto_shortlisted_count=0,
        batch_context=None,
        batch_context_mode="prefer",
        created_at=now,
        updated_at=now,
    )
    items = [
        SimpleNamespace(
            id=uuid.uuid4(),
            filename="CV_1.pdf",
            status="processed",
            stage_label="Hoàn tất",
            screening_id=uuid.uuid4(),
            masked_code="CAND-1111",
            overall_score=85.0,
            verdict="strong_match",
            knockout_passed=True,
            is_shortlisted=False,
            attachment_count=0,
            error_code=None,
            error_message=None,
        ),
        SimpleNamespace(
            id=uuid.uuid4(),
            filename="CV_2.pdf",
            status="processed",
            stage_label="Hoàn tất",
            screening_id=uuid.uuid4(),
            masked_code="CAND-2222",
            overall_score=72.0,
            verdict="potential_match",
            knockout_passed=True,
            is_shortlisted=False,
            attachment_count=0,
            error_code=None,
            error_message=None,
        ),
    ]
    res = _serialize_extraction_batch(batch, items, campaign_title="Backend")
    assert res.status == "completed"
    assert res.progress_percent == 100
    assert res.processed_count == 2


@pytest.mark.asyncio
async def test_claim_extraction_item_refreshes_batch_when_lease_expired(monkeypatch):
    import uuid

    from src.services import screening_worker_service

    expired_batch_id = uuid.uuid4()
    refreshed_batches: list[uuid.UUID] = []

    async def fake_refresh(_db, b_id):
        refreshed_batches.append(b_id)

    monkeypatch.setattr(screening_worker_service, "_refresh_batch_progress", fake_refresh)

    class FakeScalarList:
        def __init__(self, rows):
            self._rows = rows

        def all(self):
            return self._rows

        def first(self):
            return self._rows[0] if self._rows else None

    class FakeExecResult:
        def scalars(self):
            return FakeScalarList([expired_batch_id])

    class FakeDB:
        async def execute(self, _stmt):
            return FakeExecResult()

        async def scalars(self, _stmt):
            return FakeScalarList([])

    res = await screening_worker_service._claim_extraction_item_in_session(FakeDB())
    assert res is None
    assert refreshed_batches == [expired_batch_id]
