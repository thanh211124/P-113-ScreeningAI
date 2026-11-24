"""Unit tests cho Flow 5: Blind Shortlist Grid, Export, Propose/Draft Override & Final HITL Gate (US-15..US-18)."""

from __future__ import annotations

import io
import uuid
import zipfile
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.api.screenings import (
    _build_interview_focus_points,
    _compute_kpi_stats,
    _filter_and_sort_screenings,
    _guess_mime,
    _to_detail,
    _to_summary,
)
from src.main import app
from src.models.hitl import AuditLog, HITLReview
from src.models.screening import AIVerdict, ScreeningStage
from src.models.user import UserRole
from src.services.cv_parser import parse_cv_text
from src.services.export_service import (
    build_export_rows,
    render_csv_bytes,
    render_xlsx_bytes,
    sanitize_spreadsheet_cell,
)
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
    get_hitl_version,
    has_pending_override,
    is_score_overridden,
    mask_filename,
    withdraw_draft_override,
)
from src.services.screening_service import verify_evidence_quotes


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

    # Đảm bảo đã ghi đầy đủ HITLReview và AuditLog (bao gồm cả AuditLog mở khoá PII khi FINAL_SHORTLISTED)
    reviews = [x for x in db.added if isinstance(x, HITLReview)]
    audits = [x for x in db.added if isinstance(x, AuditLog)]
    assert len(reviews) == 5
    assert len(audits) == 6
    assert any(a.action == "PII_DE_ANONYMIZED" for a in audits)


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


def test_summary_pii_only_unlocked_for_final_shortlisted_when_not_blind():
    s_final = _make_screening(
        masked_code="CAND-FIN1",
        full_name="Phạm Minh Quân",
        email="quan.pham@example.com",
        flags_extra={
            "hitl_status": HITLStatus.FINAL_SHORTLISTED.value,
            "proposal": {"action": "PROPOSE_SHORTLIST", "proposed_by_name": "Recruiter A", "reason": "Rất phù hợp JD"},
            "final_decision": {"decision": "FINAL_SHORTLISTED", "decided_by_name": "HR B", "reason": "Mời phỏng vấn"},
        },
    )
    s_final.is_shortlisted = True

    s_pending = _make_screening(
        masked_code="CAND-PEN1",
        full_name="Trần Bảo Ngọc",
        email="ngoc.tran@example.com",
        flags_extra={"hitl_status": HITLStatus.PROPOSED_SHORTLIST.value},
    )

    # Blind mode bật -> tuyệt đối ẩn PII kể cả hồ sơ đã chốt
    final_blind = _to_summary(s_final, blind_mode=True)
    assert final_blind.candidate_pii is None
    assert final_blind.proposal_reason == "Rất phù hợp JD"
    assert final_blind.final_reason == "Mời phỏng vấn"

    # Blind mode tắt -> chỉ trả PII cho FINAL_SHORTLISTED, hồ sơ chưa chốt vẫn None
    final_open = _to_summary(s_final, blind_mode=False)
    assert final_open.candidate_pii is not None
    assert final_open.candidate_pii.full_name == "Phạm Minh Quân"
    assert final_open.candidate_pii.email == "quan.pham@example.com"

    pending_open = _to_summary(s_pending, blind_mode=False)
    assert pending_open.candidate_pii is None

    # Tìm theo tên/email chỉ khớp với hồ sơ FINAL_SHORTLISTED khi blind_mode=False
    assert _filter_and_sort_screenings([s_final, s_pending], q="Minh Quân", blind_mode=True) == []
    assert [r.masked_code for r in _filter_and_sort_screenings([s_final, s_pending], q="Minh Quân", blind_mode=False)] == [
        "CAND-FIN1"
    ]
    assert _filter_and_sort_screenings([s_final, s_pending], q="ngoc.tran", blind_mode=False) == []


def test_blind_mode_blocks_pii_for_unreviewed_auto_shortlist_and_builds_interview_focus():
    recruiter = _make_user(UserRole.RECRUITER)
    # Hồ sơ mới upload có is_shortlisted=True do auto_shortlist nhưng CHƯA có HR duyệt -> PII phải khóa
    s_auto_only = _make_screening(masked_code="CAND-AUTO1", full_name="Lê Minh Tâm")
    s_auto_only.is_shortlisted = True
    s_auto_only.reviewed_by_id = None
    assert derive_hitl_status(s_auto_only) == HITLStatus.PENDING_REVIEW
    assert can_reveal_pii(s_auto_only, recruiter) is False

    # Export khi blind_mode=False cũng tuyệt đối không lộ PII cho hồ sơ chưa chốt FINAL_SHORTLISTED
    _, rows_full = build_export_rows([s_auto_only], blind_mode=False)
    assert "Lê Minh Tâm" not in str(rows_full)
    assert "[ẨN DANH]" in str(rows_full)

    # awaiting_checker_count phải tính cả hồ sơ pending_review đang có pending_override
    s_ov_only = _make_screening(
        masked_code="CAND-OV1",
        flags_extra={
            "hitl_status": HITLStatus.PENDING_REVIEW.value,
            "draft_override": {"status": "pending", "proposed_scores": {"overall_score": 86.0}},
        },
    )
    stats = _compute_kpi_stats([s_auto_only, s_ov_only])
    assert stats["awaiting_checker_count"] == 1
    assert stats["pending_override_count"] == 1

    # Route /passed-cv đăng ký sẵn & _build_interview_focus_points sinh trọng tâm chuẩn bị câu hỏi phỏng vấn
    paths = set(app.openapi()["paths"].keys())
    assert "/api/campaigns/{target_id}/screenings/passed-cv" in paths

    s_passed = _make_screening(
        masked_code="CAND-PASS1",
        flags_extra={
            "hitl_status": HITLStatus.FINAL_SHORTLISTED.value,
            "date_overlap_detected": True,
            "date_overlap_months": 4,
        },
    )
    s_passed.score_breakdown["matched_mandatory_skills"] = ["Python", "FastAPI", "PostgreSQL"]
    s_passed.score_breakdown["missing_mandatory_skills"] = ["Kubernetes"]
    focus = _build_interview_focus_points(s_passed)
    kinds = [p.kind for p in focus]
    topics = [p.topic for p in focus]
    assert "missing_skill" in kinds and "Kubernetes" in topics
    assert "anomaly" in kinds
    assert "strength_probe" in kinds and "Python" in topics


def test_csv_and_xlsx_formula_injection_sanitization():
    """FIX-04: Chống CSV / Excel Formula Injection (CWE-1236) với các tiền tố =, +, -, @, tab."""
    assert sanitize_spreadsheet_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert sanitize_spreadsheet_cell("+HYPERLINK(\"http://evil.com\")") == "'+HYPERLINK(\"http://evil.com\")"
    assert sanitize_spreadsheet_cell("-1+1") == "'-1+1"
    assert sanitize_spreadsheet_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_spreadsheet_cell("  =1+1") == "'  =1+1"
    assert sanitize_spreadsheet_cell("Senior Python Engineer") == "Senior Python Engineer"

    s_malicious = _make_screening(
        masked_code="CAND-INJ1",
        full_name="=CMD|' /C calc'!A0",
        email="+evil@example.com",
        flags_extra={"hitl_status": HITLStatus.FINAL_SHORTLISTED.value},
    )
    s_malicious.is_shortlisted = True
    s_malicious.reviewer_notes = "@SUM(1+1)"

    headers, rows = build_export_rows([s_malicious], blind_mode=False)
    csv_text = render_csv_bytes(headers, rows).decode("utf-8-sig")
    assert "'=CMD|" in csv_text
    assert "'+evil@example.com" in csv_text
    assert "'@SUM(1+1)" in csv_text


@pytest.mark.asyncio
async def test_separation_of_duties_concurrency_and_state_machine_guards():
    """FIX-06, FIX-07, FIX-09: Chặn tự duyệt (Maker == Checker), kiểm tra optimistic lock, state machine & verdict update."""
    manager_a = _make_user(UserRole.HR_MANAGER, "Manager A")
    manager_b = _make_user(UserRole.HR_MANAGER, "Manager B")
    recruiter = _make_user(UserRole.RECRUITER, "Recruiter Maker")
    screening = _make_screening(overall_score=62.0, skill_score=60.0, verdict=AIVerdict.NOT_FIT)
    screening.stage = ScreeningStage.REJECTED
    db = FakeDB([screening])

    # 1. Không thể RETURN_TO_PENDING khi đang ở PENDING_REVIEW
    with pytest.raises(HITLError) as exc_info:
        await apply_final_gate_decision(
            db,
            screening=screening,
            checker=manager_a,
            decision=FinalGateDecision.RETURN_TO_PENDING,
            reason="Trả lại vô nghĩa khi chưa ai sơ duyệt.",
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "INVALID_HITL_TRANSITION"

    # 2. Không thể gửi Draft Override giữ nguyên 100% điểm cũ
    with pytest.raises(HITLError) as exc_info:
        await apply_draft_override(
            db,
            screening=screening,
            actor=recruiter,
            skill_score=screening.skill_score,
            experience_score=screening.experience_score,
            education_score=screening.education_score,
            domain_score=screening.domain_score,
            reason="Điểm không thay đổi gì cả.",
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "OVERRIDE_SCORES_UNCHANGED"

    # 3. Manager A tự gửi Draft Override -> Manager A không được tự duyệt đề xuất của chính mình (403)
    await apply_draft_override(
        db,
        screening=screening,
        actor=manager_a,
        skill_score=95.0,
        experience_score=85.0,
        education_score=82.0,
        domain_score=80.0,
        reason="Bổ sung điểm kỹ năng và kinh nghiệm sau khi kiểm tra dự án.",
    )
    with pytest.raises(HITLError) as exc_info:
        await apply_override_decision(
            db,
            screening=screening,
            checker=manager_a,
            decision=OverrideDecision.APPROVE,
        )
    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "SELF_APPROVAL_FORBIDDEN"

    # 4. Optimistic Concurrency Check: gửi sai expected_version -> 409 CONCURRENT_MODIFICATION_CONFLICT
    current_ver = get_hitl_version(screening)
    assert current_ver == 1
    with pytest.raises(HITLError) as exc_info:
        await apply_override_decision(
            db,
            screening=screening,
            checker=manager_b,
            decision=OverrideDecision.APPROVE,
            expected_version=0,
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "CONCURRENT_MODIFICATION_CONFLICT"

    # 5. Manager B (Checker != Maker) duyệt với đúng expected_version -> điểm tăng lên 87.8 và verdict tự động lên STRONG_MATCH
    await apply_override_decision(
        db,
        screening=screening,
        checker=manager_b,
        decision=OverrideDecision.APPROVE,
        expected_version=current_ver,
    )
    assert screening.overall_score == 87.8
    assert screening.ai_verdict == AIVerdict.STRONG_MATCH

    # 6. AuditLog trong apply_propose_review phải ghi đúng prev_stage trước khi mutate sang SCREENED
    screening.stage = ScreeningStage.NEW
    await apply_propose_review(
        db,
        screening=screening,
        actor=recruiter,
        action=ProposeAction.PROPOSE_SHORTLIST,
        reason="Đề xuất đưa vào danh sách phỏng vấn.",
    )
    propose_audits = [x for x in db.added if isinstance(x, AuditLog) and x.action == "PROPOSE_SHORTLIST"]
    assert len(propose_audits) == 1
    assert propose_audits[0].old_values["stage"] == "new"
    assert propose_audits[0].new_values["stage"] == "screened"

    # 7. Gửi trùng cùng một đề xuất (Idempotency guard) -> 409 DUPLICATE_PROPOSAL
    with pytest.raises(HITLError) as exc_info:
        await apply_propose_review(
            db,
            screening=screening,
            actor=recruiter,
            action=ProposeAction.PROPOSE_SHORTLIST,
            reason="Đề xuất đưa vào danh sách phỏng vấn.",
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "DUPLICATE_PROPOSAL"


def test_detail_masks_s3_key_and_attachments_in_blind_mode_and_verifies_quotes():
    """FIX-05 & OPT-02: _to_detail ẩn s3_key + tên file chứng chỉ ở Blind Mode và hậu kiểm trích dẫn AI."""
    s = _make_screening(masked_code="CAND-SEC1", full_name="Đặng Thu Thảo")
    s.deterministic_score = 80.0
    s.semantic_score = 82.0
    s.confidence_score = 0.9
    s.ai_rationale = "Ứng viên phù hợp."
    s.resume.s3_key = "campaigns/111/abcdef_CV_Dang_Thu_Thao.pdf"
    s.resume.anonymized_text = "Kinh nghiệm 4 năm phát triển hệ thống với Python, FastAPI và PostgreSQL."
    s.resume.parsed_data = {"skills": ["Python", "FastAPI"], "total_experience_years": 4.0}
    s.resume.attachments = [
        {
            "id": "att-uuid-1",
            "fileName": "Chung_Chi_AWS_Dang_Thu_Thao.pdf",
            "s3Key": "campaigns/111/999_Chung_Chi_AWS_Dang_Thu_Thao.pdf",
            "fileSize": 1024,
            "mimeType": "application/pdf",
            "matchMethod": "pii_name",
            "matchConfidence": 0.92,
        }
    ]
    s.score_breakdown["evidence_quotes"] = [
        "phát triển hệ thống với Python, FastAPI và PostgreSQL",
        "Đoạn trích dẫn do LLM tự suy diễn không có trong CV",
    ]

    blind_detail = _to_detail(s, reveal_pii=False)
    assert blind_detail.s3_key == "primary"
    assert "Thao" not in (blind_detail.s3_key or "")
    assert len(blind_detail.attachments) == 1
    assert blind_detail.attachments[0].file_name == "CV_CAND-SEC1_ATT1.pdf"
    assert blind_detail.attachments[0].s3_key == "att:0"
    assert "Thao" not in blind_detail.attachments[0].file_name
    assert blind_detail.score_breakdown.verified_evidence_quotes == [
        "phát triển hệ thống với Python, FastAPI và PostgreSQL"
    ]
    assert blind_detail.score_breakdown.unverified_evidence_quotes == [
        "Đoạn trích dẫn do LLM tự suy diễn không có trong CV"
    ]

    open_detail = _to_detail(s, reveal_pii=True)
    assert open_detail.s3_key == "campaigns/111/abcdef_CV_Dang_Thu_Thao.pdf"
    assert open_detail.attachments[0].file_name == "Chung_Chi_AWS_Dang_Thu_Thao.pdf"


def test_enhanced_pii_anonymization_masks_gender_age_and_unaccented_name():
    """FIX-10: _anonymize_text che cả giới tính, tuổi, ngày sinh và họ tên viết không dấu ở cuối CV."""
    cv_text = """
    Họ và tên: Nguyễn Văn Bình
    Giới tính: Nam
    Ngày sinh: 15/08/1998
    Tuổi: 28
    Email: binh.nv@example.com
    SĐT: 0911222333
    Địa chỉ: 123 Lê Lợi, Quận 1, TP.HCM

    Kinh nghiệm làm việc:
    - 01/2021 - 12/2024: Backend Engineer Python FastAPI PostgreSQL.
    Chứng chỉ: AWS Certified Developer cấp cho NGUYEN VAN BINH.
    """
    parsed = parse_cv_text(cv_text)
    assert "Nguyễn Văn Bình" not in parsed.anonymized_text
    assert "NGUYEN VAN BINH" not in parsed.anonymized_text
    assert "[GENDER]" in parsed.anonymized_text
    assert "[DOB]" in parsed.anonymized_text
    assert "[AGE]" in parsed.anonymized_text
    assert "[ADDRESS]" in parsed.anonymized_text

    verified, unverified = verify_evidence_quotes(
        ["Backend Engineer Python FastAPI PostgreSQL", "Câu không tồn tại trong CV"],
        parsed.anonymized_text,
    )
    assert len(verified) == 1
    assert len(unverified) == 1


@pytest.mark.asyncio
async def test_db_level_atomic_optimistic_lock_rejects_concurrent_update():
    """Kiểm tra optimistic locking nguyên tử ở tầng DB (UPDATE ... WHERE hitl_version = :current)."""
    from sqlalchemy.dialects import postgresql

    class AtomicConflictDB(FakeDB):
        supports_atomic_version = True

        def __init__(self, screenings, *, rowcount: int = 0):
            super().__init__(screenings)
            self.executed_stmts: list[object] = []
            self._rowcount = rowcount

        async def execute(self, stmt):
            self.executed_stmts.append(stmt)
            return SimpleNamespace(rowcount=self._rowcount)

    manager = _make_user(UserRole.HR_MANAGER, "HR Manager A")
    screening = _make_screening(
        overall_score=85.0,
        flags_extra={
            "hitl_status": HITLStatus.PROPOSED_SHORTLIST.value,
            "hitl_version": 2,
        },
    )
    conflict_db = AtomicConflictDB([screening], rowcount=0)

    # Giả lập phiên khác vừa commit trước khi câu UPDATE nguyên tử chạy -> rowcount == 0 -> 409
    with pytest.raises(HITLError) as exc_info:
        await apply_final_gate_decision(
            conflict_db,
            screening=screening,
            checker=manager,
            decision=FinalGateDecision.FINAL_SHORTLISTED,
            reason="Đồng ý đưa vào danh sách phỏng vấn.",
            expected_version=2,
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "CONCURRENT_MODIFICATION_CONFLICT"
    # Không được mutate state hay ghi AuditLog/HITLReview khi DB atomic lock fail
    assert screening.is_shortlisted is False
    assert screening.stage == ScreeningStage.SCREENED
    assert conflict_db.added == []
    assert len(conflict_db.executed_stmts) == 1
    compiled = conflict_db.executed_stmts[0].compile(dialect=postgresql.dialect())
    compiled_sql = str(compiled)
    assert "UPDATE screenings" in compiled_sql
    assert "coalesce" in compiled_sql.lower()
    assert "hitl_version" in compiled.params.values()
    assert 2 in compiled.params.values()


def test_pii_anonymization_preserves_technical_terms_and_masks_name_variants():
    """Kiểm tra _anonymize_text không che nhầm từ kỹ thuật (An/Long) và che đủ biến thể họ tên (đảo ngược, NFD, slug)."""
    import unicodedata

    # 1. Ứng viên tên đơn ngắn/trùng từ kỹ thuật ("Long", "An")
    cv_short_name = """
    Họ và tên: Long
    Email: long.dev@example.com
    SĐT: 0912345678

    Kinh nghiệm làm việc:
    - 01/2022 - 12/2024: Backend Engineer xây dựng dịch vụ Golang với long polling và long-term caching.
    """
    parsed_long = parse_cv_text(cv_short_name)
    assert "Golang" in parsed_long.anonymized_text
    assert "long polling" in parsed_long.anonymized_text
    assert "long-term" in parsed_long.anonymized_text
    assert f"Họ và tên: [{parsed_long.masked_code}]" in parsed_long.anonymized_text

    cv_an = """
    Họ và tên: An
    Email: an.dev@example.com

    Kinh nghiệm làm việc:
    - 01/2022 - 12/2024: Phát triển ứng dụng Android và Angular với hệ thống analytics.
    """
    parsed_an = parse_cv_text(cv_an)
    assert "Android" in parsed_an.anonymized_text
    assert "Angular" in parsed_an.anonymized_text
    assert "analytics" in parsed_an.anonymized_text
    assert f"Họ và tên: [{parsed_an.masked_code}]" in parsed_an.anonymized_text

    # 2. Ứng viên tên đầy đủ với nhiều biến thể: NFD, không dấu, đảo ngược, dấu gạch dưới, slug + SĐT quốc tế
    nfd_name = unicodedata.normalize("NFD", "Nguyễn Văn Bình")
    cv_variants = f"""
    Họ và tên: {nfd_name}
    Email: binh@example.com
    Phone: +1 (415) 555-0192 / +81 90-1234-5678

    Kinh nghiệm làm việc:
    - 01/2021 - 12/2024: Backend Engineer Python FastAPI.
    Chứng chỉ cấp cho Binh Nguyen, Binh Nguyen Van, NGUYEN, VAN BINH, Nguyen_Van_Binh và handle nguyenvanbinh.
    """
    parsed_var = parse_cv_text(cv_variants)
    anon = parsed_var.anonymized_text
    assert "Nguyễn Văn Bình" not in anon
    assert nfd_name not in anon
    assert "Binh Nguyen" not in anon
    assert "NGUYEN, VAN BINH" not in anon
    assert "Nguyen_Van_Binh" not in anon
    assert "nguyenvanbinh" not in anon
    assert "415" not in anon
    assert "1234-5678" not in anon
    assert "Backend Engineer Python FastAPI" in anon


def test_calculate_weighted_overall_validates_weights_sum_and_non_negative():
    """Kiểm tra calculate_weighted_overall từ chối trọng số âm hoặc tổng != 1.0 và giữ độ chính xác Decimal."""
    assert (
        calculate_weighted_overall(
            skill_score=90.0,
            experience_score=85.0,
            education_score=82.0,
            domain_score=80.0,
            weights=None,
        )
        == 85.8
    )

    # Tổng trọng số khác 1.0 -> ValueError
    with pytest.raises(ValueError, match="Tổng trọng số"):
        calculate_weighted_overall(
            skill_score=80.0,
            experience_score=80.0,
            education_score=80.0,
            domain_score=80.0,
            weights={
                "skill_weight": 0.50,
                "experience_weight": 0.50,
                "education_weight": 0.25,
                "domain_weight": 0.25,
            },
        )

    # Trọng số âm -> ValueError
    with pytest.raises(ValueError, match="không âm"):
        calculate_weighted_overall(
            skill_score=80.0,
            experience_score=80.0,
            education_score=80.0,
            domain_score=80.0,
            weights={
                "skill_weight": -0.20,
                "experience_weight": 0.60,
                "education_weight": 0.30,
                "domain_weight": 0.30,
            },
        )



