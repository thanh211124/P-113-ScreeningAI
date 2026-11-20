"""Unit tests cho Flow 5: Blind Shortlist Grid, Export, Propose/Draft Override & Final HITL Gate (US-15..US-18)."""

from __future__ import annotations

import io
import uuid
import zipfile
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.api.screenings import _compute_kpi_stats, _filter_and_sort_screenings, _guess_mime, _to_summary
from src.main import app
from src.models.hitl import AuditLog, HITLReview
from src.models.screening import AIVerdict, ScreeningStage
from src.models.user import UserRole
from src.services.export_service import build_export_rows, render_csv_bytes, render_xlsx_bytes
from src.services.hitl_service import (
    FinalGateDecision,
    HITLError,
    HITLStatus,
    OverrideDecision,
    ProposeAction,
    apply_draft_override,
    apply_final_gate_decision,
    apply_override_decision,
    apply_propose_review,
    calculate_weighted_overall,
    can_reveal_pii,
    compute_warning_flags,
    derive_hitl_status,
    has_pending_override,
    is_score_overridden,
    mask_filename,
    withdraw_draft_override,
)


class FakeDB:
    """AsyncSession giả lập nhẹ để test business logic + audit trail mà không cần DB thật."""

    def __init__(self, screenings: list[SimpleNamespace] | None = None):
        self.added: list[object] = []
        self._screenings = screenings or []
        self.flush = AsyncMock()

    def add(self, obj: object) -> None:
        self.added.append(obj)

    async def execute(self, _stmt):
        screenings = self._screenings

        class _Scalars:
            def all(self):
                return list(screenings)

        class _Result:
            def scalars(self):
                return _Scalars()

        return _Result()


def _make_user(role: UserRole, name: str = "Test User") -> SimpleNamespace:
    return SimpleNamespace(id=uuid.uuid4(), full_name=name, role=role)


def _make_screening(
    *,
    masked_code: str = "CAND-1001",
    full_name: str = "Nguyễn Văn An",
    email: str = "an@example.com",
    overall_score: float = 78.5,
    skill_score: float = 80.0,
    experience_score: float = 75.0,
    education_score: float = 82.0,
    domain_score: float = 77.0,
    rank_position: int = 1,
    verdict: AIVerdict = AIVerdict.POTENTIAL_MATCH,
    knockout_passed: bool = True,
    flags_extra: dict | None = None,
) -> SimpleNamespace:
    flags = {
        "knockout_passed": knockout_passed,
        "knockout_reasons": [] if knockout_passed else ["Thiếu kinh nghiệm"],
        "date_overlap_detected": False,
        "employment_gap_detected": False,
        "salary_expectation_exceeded": False,
        "anomalies": [],
    }
    if flags_extra:
        flags.update(flags_extra)

    candidate = SimpleNamespace(
        masked_code=masked_code,
        full_name=full_name,
        email=email,
        phone="0912345678",
    )
    resume = SimpleNamespace(
        original_filename=f"{full_name.replace(' ', '_')}_CV.pdf",
        attachments=[],
    )

    class _ScreeningStub:
        def __init__(self):
            self.id = uuid.uuid4()
            self.job_id = uuid.uuid4()
            self.candidate_id = uuid.uuid4()
            self.resume_id = uuid.uuid4()
            self.candidate = candidate
            self.resume = resume
            self.stage = ScreeningStage.SCREENED
            self.rank_position = rank_position
            self.overall_score = overall_score
            self.skill_score = skill_score
            self.experience_score = experience_score
            self.education_score = education_score
            self.ai_verdict = verdict
            self.is_shortlisted = False
            self.is_rejected = False
            self.reviewed_by_id = None
            self.reviewed_at = None
            self.reviewer_notes = None
            self.created_at = datetime(2026, 11, 20, tzinfo=UTC)
            self.updated_at = datetime(2026, 11, 20, tzinfo=UTC)
            self.flags = flags
            self.score_breakdown = {
                "skill_score": skill_score,
                "experience_score": experience_score,
                "education_score": education_score,
                "domain_score": domain_score,
                "overall_score": overall_score,
                "weights_used": {
                    "skill_weight": 0.40,
                    "experience_weight": 0.30,
                    "education_weight": 0.15,
                    "domain_weight": 0.15,
                },
            }

        @property
        def masked_code(self) -> str:
            return self.candidate.masked_code

        @property
        def knockout_passed(self) -> bool:
            return bool(self.flags.get("knockout_passed", True))

        @property
        def knockout_reasons(self) -> list[str]:
            return list(self.flags.get("knockout_reasons") or [])

        @property
        def domain_score(self) -> float:
            return float(self.score_breakdown.get("domain_score", 0.0))

    return _ScreeningStub()


def test_flow5_routes_registered_on_fastapi_app():
    paths = set(app.openapi()["paths"].keys())
    expected = {
        "/api/campaigns/{target_id}/screenings",
        "/api/campaigns/{target_id}/screenings/export",
        "/api/campaigns/{target_id}/screenings/bulk-propose",
        "/api/campaigns/{target_id}/screenings/bulk-final-decision",
        "/api/campaigns/{target_id}/screenings/{screening_id}/propose",
        "/api/campaigns/{target_id}/screenings/{screening_id}/override-draft",
        "/api/campaigns/{target_id}/screenings/{screening_id}/override-decision",
        "/api/campaigns/{target_id}/screenings/{screening_id}/final-decision",
        "/api/campaigns/{target_id}/screenings/{screening_id}/hitl-history",
    }
    assert expected.issubset(paths)


def test_guess_mime_supports_images_and_documents():
    assert _guess_mime("cv.pdf") == "application/pdf"
    assert _guess_mime("scan.PNG") == "image/png"
    assert _guess_mime("photo.jpeg") == "image/jpeg"
    assert _guess_mime("cert.webp") == "image/webp"


@pytest.mark.asyncio
async def test_maker_checker_full_lifecycle_propose_override_and_final_gate():
    recruiter = _make_user(UserRole.RECRUITER, "Quyền Recruiter")
    manager = _make_user(UserRole.HR_MANAGER, "Lan HR Manager")
    screening = _make_screening(overall_score=78.5)
    db = FakeDB([screening])

    # 1. Ban đầu ở trạng thái pending_review, PII bị khóa
    assert derive_hitl_status(screening) == HITLStatus.PENDING_REVIEW
    assert can_reveal_pii(screening, recruiter) is False

    # 2. Recruiter sơ duyệt loại mà không ghi lý do -> 422
    with pytest.raises(HITLError) as exc_info:
        await apply_propose_review(db, screening=screening, actor=recruiter, action=ProposeAction.PROPOSE_REJECT, reason="")
    assert exc_info.value.status_code == 422

    # 3. Recruiter sơ duyệt PROPOSE_SHORTLIST -> vẫn khóa PII & chưa is_shortlisted
    await apply_propose_review(
        db,
        screening=screening,
        actor=recruiter,
        action=ProposeAction.PROPOSE_SHORTLIST,
        reason="Kinh nghiệm FastAPI phù hợp với team backend.",
    )
    assert derive_hitl_status(screening) == HITLStatus.PROPOSED_SHORTLIST
    assert screening.is_shortlisted is False
    assert can_reveal_pii(screening, recruiter) is False

    # 4. Recruiter gửi Draft Override với lý do quá ngắn -> 422
    with pytest.raises(HITLError) as exc_info:
        await apply_draft_override(
            db,
            screening=screening,
            actor=recruiter,
            skill_score=90.0,
            experience_score=85.0,
            education_score=82.0,
            domain_score=80.0,
            reason="ngắn",
        )
    assert exc_info.value.status_code == 422

    # 5. Recruiter gửi Draft Override hợp lệ -> điểm chính CHƯA đổi, cờ pending_override bật
    await apply_draft_override(
        db,
        screening=screening,
        actor=recruiter,
        skill_score=90.0,
        experience_score=85.0,
        education_score=82.0,
        domain_score=80.0,
        reason="Ứng viên có dự án open-source FastAPI thực tế 2 năm nhưng AI bỏ sót trong phần dự án.",
    )
    assert has_pending_override(screening) is True
    assert "pending_override" in compute_warning_flags(screening)
    assert screening.overall_score == 78.5  # chưa bị ghi đè khi chưa duyệt

    expected_weighted = calculate_weighted_overall(
        skill_score=90.0,
        experience_score=85.0,
        education_score=82.0,
        domain_score=80.0,
        weights=screening.score_breakdown["weights_used"],
    )
    assert expected_weighted == 85.8

    # 6. Recruiter tự duyệt sửa điểm hoặc tự chốt Final Gate -> 403 FORBIDDEN
    with pytest.raises(HITLError) as exc_info:
        await apply_override_decision(db, screening=screening, checker=recruiter, decision=OverrideDecision.APPROVE)
    assert exc_info.value.status_code == 403

    with pytest.raises(HITLError) as exc_info:
        await apply_final_gate_decision(
            db, screening=screening, checker=recruiter, decision=FinalGateDecision.FINAL_SHORTLISTED
        )
    assert exc_info.value.status_code == 403

    # 7. HR Manager cố chốt Final Gate khi còn Draft Override đang chờ -> 409
    with pytest.raises(HITLError) as exc_info:
        await apply_final_gate_decision(
            db, screening=screening, checker=manager, decision=FinalGateDecision.FINAL_SHORTLISTED
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "PENDING_OVERRIDE_UNRESOLVED"

    # 8. HR Manager duyệt sửa điểm -> điểm được cập nhật, lưu original_ai_scores
    await apply_override_decision(
        db,
        screening=screening,
        checker=manager,
        decision=OverrideDecision.APPROVE,
        notes="Đã kiểm chứng link GitHub trên CV gốc, đồng ý nâng điểm.",
    )
    assert has_pending_override(screening) is False
    assert is_score_overridden(screening) is True
    assert screening.overall_score == 85.8
    assert screening.score_breakdown["original_ai_scores"]["overall_score"] == 78.5

    # 9. HR Manager chốt FINAL_SHORTLISTED -> mở khóa PII
    await apply_final_gate_decision(
        db,
        screening=screening,
        checker=manager,
        decision=FinalGateDecision.FINAL_SHORTLISTED,
        reason="Đạt yêu cầu đầu vào, chuyển mời phỏng vấn.",
    )
    assert derive_hitl_status(screening) == HITLStatus.FINAL_SHORTLISTED
    assert screening.stage == ScreeningStage.SHORTLISTED
    assert screening.is_shortlisted is True
    assert can_reveal_pii(screening, recruiter) is True

    # 10. Recruiter không được sửa hồ sơ đã chốt cuối
    with pytest.raises(HITLError) as exc_info:
        await apply_propose_review(
            db,
            screening=screening,
            actor=recruiter,
            action=ProposeAction.PROPOSE_REJECT,
            reason="Muốn đổi ý sau khi chốt.",
        )
    assert exc_info.value.status_code == 409

    # 11. HR Manager RETURN_TO_PENDING -> khóa lại PII, Recruiter có thể sơ duyệt lại
    await apply_final_gate_decision(
        db,
        screening=screening,
        checker=manager,
        decision=FinalGateDecision.RETURN_TO_PENDING,
        reason="Kiểm tra thêm chứng chỉ tiếng Anh trước khi chốt.",
    )
    assert derive_hitl_status(screening) == HITLStatus.RETURNED_TO_PENDING
    assert screening.is_shortlisted is False
    assert can_reveal_pii(screening, recruiter) is False

    # Đảm bảo đã ghi đầy đủ HITLReview và AuditLog
    reviews = [x for x in db.added if isinstance(x, HITLReview)]
    audits = [x for x in db.added if isinstance(x, AuditLog)]
    assert len(reviews) == 5
    assert len(audits) == 5


@pytest.mark.asyncio
async def test_override_reject_keeps_original_ai_score():
    recruiter = _make_user(UserRole.RECRUITER)
    manager = _make_user(UserRole.HR_MANAGER)
    screening = _make_screening(overall_score=62.0, skill_score=60.0)
    db = FakeDB([screening])

    await apply_draft_override(
        db,
        screening=screening,
        actor=recruiter,
        skill_score=90.0,
        experience_score=80.0,
        education_score=80.0,
        domain_score=80.0,
        reason="Đề xuất nâng điểm do ứng viên có tiềm năng phát triển tốt.",
    )

    with pytest.raises(HITLError) as exc_info:
        await apply_override_decision(db, screening=screening, checker=manager, decision=OverrideDecision.REJECT, notes="")
    assert exc_info.value.status_code == 422

    await apply_override_decision(
        db,
        screening=screening,
        checker=manager,
        decision=OverrideDecision.REJECT,
        notes="Không có bằng chứng cụ thể trong CV để tăng 30 điểm kỹ năng.",
    )
    assert has_pending_override(screening) is False
    assert is_score_overridden(screening) is False
    assert screening.overall_score == 62.0


def test_blind_shortlist_filters_sorting_and_kpis():
    s1 = _make_screening(
        masked_code="CAND-A001",
        overall_score=91.0,
        skill_score=95.0,
        rank_position=1,
        verdict=AIVerdict.STRONG_MATCH,
        flags_extra={"hitl_status": HITLStatus.FINAL_SHORTLISTED.value},
    )
    s1.is_shortlisted = True
    s2 = _make_screening(
        masked_code="CAND-B002",
        overall_score=72.0,
        skill_score=70.0,
        rank_position=2,
        verdict=AIVerdict.POTENTIAL_MATCH,
        flags_extra={
            "hitl_status": HITLStatus.PROPOSED_SHORTLIST.value,
            "date_overlap_detected": True,
            "date_overlap_months": 5,
            "draft_override": {"status": "pending", "proposed_scores": {"overall_score": 82.0}},
        },
    )
    s3 = _make_screening(
        masked_code="CAND-C003",
        overall_score=0.0,
        skill_score=0.0,
        rank_position=3,
        verdict=AIVerdict.NOT_FIT,
        knockout_passed=False,
        flags_extra={"hitl_status": HITLStatus.FINAL_REJECTED.value},
    )
    s3.is_rejected = True

    rows = [s1, s2, s3]
    stats = _compute_kpi_stats(rows)
    assert stats["final_shortlisted_count"] == 1
    assert stats["proposed_shortlist_count"] == 1
    assert stats["pending_override_count"] == 1
    assert stats["final_rejected_count"] == 1
    assert stats["anomaly_count"] == 2  # s2 (overlap + pending_override) & s3 (knockout_failed)

    assert [r.masked_code for r in _filter_and_sort_screenings(rows, min_score=70, max_score=85)] == ["CAND-B002"]
    assert [r.masked_code for r in _filter_and_sort_screenings(rows, flag_type="date_overlap")] == ["CAND-B002"]
    assert [r.masked_code for r in _filter_and_sort_screenings(rows, flag_type="pending_override")] == ["CAND-B002"]
    assert [r.masked_code for r in _filter_and_sort_screenings(rows, flag_type="knockout_failed")] == ["CAND-C003"]
    assert [r.masked_code for r in _filter_and_sort_screenings(rows, hitl_status=HITLStatus.FINAL_SHORTLISTED)] == [
        "CAND-A001"
    ]
    assert [
        r.masked_code
        for r in _filter_and_sort_screenings(rows, sort_by="skill_score", sort_order="desc")
    ] == ["CAND-A001", "CAND-B002", "CAND-C003"]


def test_export_csv_and_xlsx_respect_blind_mode():
    s_unlocked = _make_screening(
        masked_code="CAND-OPEN",
        full_name="Trần Minh Khoa",
        email="khoa@example.com",
        overall_score=88.5,
        flags_extra={"hitl_status": HITLStatus.FINAL_SHORTLISTED.value},
    )
    s_unlocked.is_shortlisted = True

    s_blind = _make_screening(
        masked_code="CAND-LOCK",
        full_name="Lê Thị Hương",
        email="huong@example.com",
        overall_score=74.0,
        flags_extra={"hitl_status": HITLStatus.PROPOSED_SHORTLIST.value, "employment_gap_detected": True},
    )

    # 1. Blind Mode ON -> tuyệt đối không lộ PII
    headers_blind, rows_blind = build_export_rows([s_unlocked, s_blind], blind_mode=True)
    csv_bytes = render_csv_bytes(headers_blind, rows_blind)
    assert csv_bytes.startswith(b"\xef\xbb\xbf")
    csv_text = csv_bytes.decode("utf-8-sig")
    assert "CAND-OPEN" in csv_text
    assert "CAND-LOCK" in csv_text
    assert "Trần Minh Khoa" not in csv_text
    assert "khoa@example.com" not in csv_text
    assert "Lê Thị Hương" not in csv_text

    # 2. Blind Mode OFF (HR Manager) -> chỉ lộ PII cho FINAL_SHORTLISTED, ứng viên chưa chốt vẫn [ẨN DANH]
    headers_full, rows_full = build_export_rows([s_unlocked, s_blind], blind_mode=False)
    full_csv = render_csv_bytes(headers_full, rows_full).decode("utf-8-sig")
    assert "Trần Minh Khoa" in full_csv
    assert "khoa@example.com" in full_csv
    assert "Lê Thị Hương" not in full_csv
    assert "[ẨN DANH]" in full_csv

    # 3. XLSX hợp lệ (valid OOXML zip archive)
    xlsx_bytes = render_xlsx_bytes(headers_blind, rows_blind, sheet_name="Shortlist P113")
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        names = set(zf.namelist())
        assert "[Content_Types].xml" in names
        assert "xl/workbook.xml" in names
        assert "xl/worksheets/sheet1.xml" in names
        sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "CAND-OPEN" in sheet_xml
        assert "Trần Minh Khoa" not in sheet_xml


def test_server_side_blind_mode_masks_filename_and_blocks_pii_search():
    s = _make_screening(masked_code="CAND-BLIND1", full_name="Nguyen Van BiMat")
    assert mask_filename("CAND-BLIND1", "Nguyen_Van_BiMat_CV.pdf") == "CV_CAND-BLIND1.pdf"

    blind_summary = _to_summary(s, blind_mode=True)
    assert blind_summary.original_filename == "CV_CAND-BLIND1.pdf"
    assert "BiMat" not in blind_summary.original_filename

    open_summary = _to_summary(s, blind_mode=False)
    assert "BiMat" in open_summary.original_filename

    # Tìm theo tên thật trong filename khi blind_mode=True phải trả rỗng (chống dò PII)
    assert _filter_and_sort_screenings([s], q="BiMat", blind_mode=True) == []
    assert [r.masked_code for r in _filter_and_sort_screenings([s], q="BLIND1", blind_mode=True)] == ["CAND-BLIND1"]
    assert [r.masked_code for r in _filter_and_sort_screenings([s], q="BiMat", blind_mode=False)] == ["CAND-BLIND1"]


def test_hitl_queue_filters_awaiting_checker_maker_and_finalized():
    s_pending = _make_screening(masked_code="CAND-1", flags_extra={"hitl_status": HITLStatus.PENDING_REVIEW.value})
    s_returned = _make_screening(masked_code="CAND-2", flags_extra={"hitl_status": HITLStatus.RETURNED_TO_PENDING.value})
    s_prop_sl = _make_screening(masked_code="CAND-3", flags_extra={"hitl_status": HITLStatus.PROPOSED_SHORTLIST.value})
    s_prop_rj = _make_screening(masked_code="CAND-4", flags_extra={"hitl_status": HITLStatus.PROPOSED_REJECT.value})
    s_ov_only = _make_screening(
        masked_code="CAND-5",
        flags_extra={
            "hitl_status": HITLStatus.PENDING_REVIEW.value,
            "draft_override": {"status": "pending", "proposed_scores": {"overall_score": 88.0}},
        },
    )
    s_final = _make_screening(masked_code="CAND-6", flags_extra={"hitl_status": HITLStatus.FINAL_SHORTLISTED.value})

    rows = [s_pending, s_returned, s_prop_sl, s_prop_rj, s_ov_only, s_final]
    assert {r.masked_code for r in _filter_and_sort_screenings(rows, hitl_queue="awaiting_checker")} == {
        "CAND-3",
        "CAND-4",
        "CAND-5",
    }
    assert {r.masked_code for r in _filter_and_sort_screenings(rows, hitl_queue="awaiting_maker")} == {
        "CAND-1",
        "CAND-2",
        "CAND-5",
    }
    assert {r.masked_code for r in _filter_and_sort_screenings(rows, hitl_queue="finalized")} == {"CAND-6"}


@pytest.mark.asyncio
async def test_withdraw_draft_override_permissions_and_cleanup():
    recruiter_owner = _make_user(UserRole.RECRUITER, "Owner Recruiter")
    recruiter_other = _make_user(UserRole.RECRUITER, "Other Recruiter")
    screening = _make_screening(overall_score=70.0)
    db = FakeDB([screening])

    # Chưa có đề xuất -> 409
    with pytest.raises(HITLError) as exc_info:
        await withdraw_draft_override(db, screening=screening, actor=recruiter_owner)
    assert exc_info.value.status_code == 409

    await apply_draft_override(
        db,
        screening=screening,
        actor=recruiter_owner,
        skill_score=85.0,
        experience_score=80.0,
        education_score=75.0,
        domain_score=75.0,
        reason="Bổ sung kinh nghiệm dự án thực tế chưa được AI cộng điểm.",
    )
    assert has_pending_override(screening) is True

    # Recruiter khác không được rút đề xuất của người khác -> 403
    with pytest.raises(HITLError) as exc_info:
        await withdraw_draft_override(db, screening=screening, actor=recruiter_other)
    assert exc_info.value.status_code == 403

    # Chính người gửi rút thành công
    await withdraw_draft_override(db, screening=screening, actor=recruiter_owner)
    assert has_pending_override(screening) is False
    assert "pending_override" not in compute_warning_flags(screening)

