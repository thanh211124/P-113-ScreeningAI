"""Flow 5 — Human-in-the-Loop (HITL) Maker-Checker Service (US-15, US-17, US-18).

Kiến trúc lưu trữ tương thích 100% với schema V1 trên Neon PostgreSQL (không cần sửa enum DB):
- Bảng `hitl_reviews`: lưu toàn bộ lịch sử sơ duyệt, đề xuất sửa điểm, duyệt sửa điểm và chốt cuối.
- Bảng `audit_logs`: lưu dấu vết kiểm toán bất biến (PROPOSE_*, DRAFT_OVERRIDE_*, OVERRIDE_*, FINAL_*, PII_DE_ANONYMIZED).
- Cột JSONB `screenings.flags`:
  - `hitl_status`: pending_review | proposed_shortlist | proposed_reject | final_shortlisted | final_rejected | returned_to_pending
  - `proposal`: thông tin sơ duyệt của Recruiter (Maker)
  - `draft_override`: đề xuất sửa điểm đang chờ / đã duyệt / đã bác bỏ
  - `final_decision`: quyết định chốt cuối của HR Manager (Checker)
"""

from __future__ import annotations

import enum
import math
import uuid
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import Integer, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from src.models.base import utc_now
from src.models.hitl import AuditLog, HITLAction, HITLReview
from src.models.screening import AIVerdict, Screening, ScreeningStage
from src.models.user import User, UserRole
from src.services.shortlist_service import rerank_campaign_screenings


class HITLStatus(enum.StrEnum):
    PENDING_REVIEW = "pending_review"
    PROPOSED_SHORTLIST = "proposed_shortlist"
    PROPOSED_REJECT = "proposed_reject"
    FINAL_SHORTLISTED = "final_shortlisted"
    FINAL_REJECTED = "final_rejected"
    RETURNED_TO_PENDING = "returned_to_pending"


class ProposeAction(enum.StrEnum):
    PROPOSE_SHORTLIST = "PROPOSE_SHORTLIST"
    PROPOSE_REJECT = "PROPOSE_REJECT"


class FinalGateDecision(enum.StrEnum):
    FINAL_SHORTLISTED = "FINAL_SHORTLISTED"
    FINAL_REJECTED = "FINAL_REJECTED"
    RETURN_TO_PENDING = "RETURN_TO_PENDING"


class OverrideDecision(enum.StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class HITLError(Exception):
    """Lỗi nghiệp vụ trong luồng Maker-Checker HITL."""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def user_role_str(user: User) -> str:
    return user.role.value.lower() if hasattr(user.role, "value") else str(user.role).lower()


def is_checker(user: User) -> bool:
    return user_role_str(user) in (UserRole.HR_MANAGER.value, UserRole.ADMIN.value)


def _safe_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def derive_hitl_status(screening: Screening) -> HITLStatus:
    """Suy ra trạng thái HITL hiện tại, tương thích ngược với dữ liệu cũ trước Flow 5."""
    flags = _safe_dict(screening.flags)
    raw_status = flags.get("hitl_status")
    if isinstance(raw_status, str):
        try:
            return HITLStatus(raw_status)
        except ValueError:
            pass

    if screening.is_shortlisted and screening.reviewed_by_id is not None:
        return HITLStatus.FINAL_SHORTLISTED
    if screening.is_rejected and screening.reviewed_by_id is not None:
        return HITLStatus.FINAL_REJECTED
    return HITLStatus.PENDING_REVIEW


def get_draft_override(screening: Screening) -> dict[str, Any] | None:
    flags = _safe_dict(screening.flags)
    raw = flags.get("draft_override")
    return dict(raw) if isinstance(raw, dict) else None


def has_pending_override(screening: Screening) -> bool:
    ov = get_draft_override(screening)
    return bool(ov and ov.get("status") == "pending")


def is_score_overridden(screening: Screening) -> bool:
    bd = _safe_dict(screening.score_breakdown)
    if bd.get("score_overridden"):
        return True
    ov = get_draft_override(screening)
    return bool(ov and ov.get("status") == "approved")


def get_hitl_version(screening: Screening) -> int:
    flags = _safe_dict(screening.flags)
    raw = flags.get("hitl_version", 0)
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return 0


def _check_and_bump_version(flags: dict[str, Any], expected_version: int | None) -> int:
    raw = flags.get("hitl_version", 0)
    try:
        current = max(0, int(raw))
    except (TypeError, ValueError):
        current = 0
    if expected_version is not None and expected_version != current:
        raise HITLError(
            409,
            "CONCURRENT_MODIFICATION_CONFLICT",
            "Hồ sơ vừa được cập nhật bởi phiên làm việc khác. Vui lòng tải lại dữ liệu mới nhất trước khi thao tác.",
        )
    next_version = current + 1
    flags["hitl_version"] = next_version
    return next_version


async def _atomic_update_hitl_flags(
    db: AsyncSession,
    *,
    screening: Screening,
    flags: dict[str, Any],
    expected_version: int | None,
) -> int:
    """Optimistic locking nguyên tử ở tầng DB (chống Race Condition giữa các phiên đồng thời).

    - Kiểm tra `expected_version` và tăng `flags["hitl_version"]`.
    - Thực thi câu lệnh nguyên tử `UPDATE screenings SET flags = :flags WHERE id = :id AND
      COALESCE((flags->>'hitl_version')::int, 0) = :current` trên PostgreSQL AsyncSession.
    - Nếu `rowcount == 0`, phiên làm việc khác đã commit trước -> raise 409 CONCURRENT_MODIFICATION_CONFLICT.
    """
    current = get_hitl_version(screening)
    next_version = _check_and_bump_version(flags, expected_version)
    if isinstance(db, AsyncSession) or getattr(db, "supports_atomic_version", False):
        db_version_expr = func.coalesce(
            cast(Screening.flags["hitl_version"].astext, Integer),
            0,
        )
        stmt = (
            update(Screening)
            .where(
                Screening.id == screening.id,
                db_version_expr == current,
            )
            .values(flags=flags)
            .execution_options(synchronize_session=False)
        )
        result = await db.execute(stmt)
        if getattr(result, "rowcount", None) == 0:
            raise HITLError(
                409,
                "CONCURRENT_MODIFICATION_CONFLICT",
                "Hồ sơ vừa được cập nhật bởi phiên làm việc khác. Vui lòng tải lại dữ liệu mới nhất trước khi thao tác.",
            )
    screening.flags = flags
    return next_version


def _derive_verdict_from_score(overall_score: float, *, knockout_passed: bool) -> AIVerdict:
    if not knockout_passed or overall_score < 65.0:
        return AIVerdict.NOT_FIT
    if overall_score >= 80.0:
        return AIVerdict.STRONG_MATCH
    return AIVerdict.POTENTIAL_MATCH


def compute_warning_flags(screening: Screening) -> list[str]:
    """Chuẩn hóa danh sách mã cờ cảnh báo để hiển thị badge và lọc trên Blind Shortlist Grid."""
    flags = _safe_dict(screening.flags)
    codes: list[str] = []
    if not bool(flags.get("knockout_passed", True)):
        codes.append("knockout_failed")
    if bool(flags.get("date_overlap_detected", False)):
        codes.append("date_overlap")
    if bool(flags.get("employment_gap_detected", False)):
        codes.append("employment_gap")
    if bool(flags.get("salary_expectation_exceeded", False)):
        codes.append("salary_exceeded")
    if has_pending_override(screening):
        codes.append("pending_override")
    anomalies = flags.get("anomalies") or []
    has_other_anomaly = any(
        isinstance(a, str)
        and "chồng lấn thời gian" not in a.lower()
        and "khoảng trống việc làm" not in a.lower()
        for a in anomalies
    )
    if has_other_anomaly or (anomalies and not any(c in codes for c in ("date_overlap", "employment_gap"))):
        codes.append("anomaly_other")
    return codes


def can_reveal_pii(screening: Screening, user: User, *, include_pii: bool = False) -> bool:
    """Quy tắc Ẩn danh:
    - Trước khi CV được HR Manager thông qua Shortlist (`FINAL_SHORTLISTED`),
      cả HR Manager và Recruiter đều CHỈ được xem ở chế độ ẩn danh.
    - Sau khi hồ sơ đã qua Final Gate (`FINAL_SHORTLISTED`), mới cho phép mở khóa PII và xem bản gốc PDF.
    """
    _ = (user, include_pii)
    return derive_hitl_status(screening) == HITLStatus.FINAL_SHORTLISTED


_SCORE_INPUT_QUANT = Decimal("0.0001")


def _to_decimal_value(value: Any, name: str, *, allow_negative: bool = True) -> Decimal:
    """Chuyển đổi an toàn int/Decimal/float sang Decimal với độ chính xác xác định (tránh nhiễu binary float)."""
    if isinstance(value, bool):
        raise ValueError(f"Giá trị '{name}' không hợp lệ: {value!r}")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"Giá trị '{name}' phải là số hữu hạn (nhận được {value}).")
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    else:
        try:
            fval = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Giá trị '{name}' không hợp lệ: {value!r}") from exc
        if not math.isfinite(fval):
            raise ValueError(f"Giá trị '{name}' phải là số hữu hạn (nhận được {fval}).")
        try:
            dec = Decimal(f"{fval:.6f}").quantize(_SCORE_INPUT_QUANT, rounding=ROUND_HALF_UP)
        except InvalidOperation as exc:
            raise ValueError(f"Giá trị '{name}' không hợp lệ: {value!r}") from exc
    if not allow_negative and dec < Decimal("0"):
        raise ValueError(f"Trọng số '{name}' phải là số hữu hạn không âm (nhận được {dec}).")
    return dec


def calculate_weighted_overall(
    *,
    skill_score: float | int | Decimal,
    experience_score: float | int | Decimal,
    education_score: float | int | Decimal,
    domain_score: float | int | Decimal,
    weights: dict[str, Any] | None,
) -> float:
    """Tính điểm tổng có trọng số hoàn toàn bằng Python với độ chính xác Decimal (No LLM arithmetic).

    Yêu cầu các trọng số đều không âm và có tổng bằng 1.0 (sai số cho phép 1e-4).
    """
    w = _safe_dict(weights)
    w_skill = _to_decimal_value(w.get("skill_weight", Decimal("0.40")), "skill_weight", allow_negative=False)
    w_exp = _to_decimal_value(w.get("experience_weight", Decimal("0.30")), "experience_weight", allow_negative=False)
    w_edu = _to_decimal_value(w.get("education_weight", Decimal("0.15")), "education_weight", allow_negative=False)
    w_domain = _to_decimal_value(w.get("domain_weight", Decimal("0.15")), "domain_weight", allow_negative=False)

    total_w = w_skill + w_exp + w_edu + w_domain
    if total_w <= Decimal("0") or abs(total_w - Decimal("1")) > Decimal("0.0001"):
        raise ValueError(
            f"Tổng trọng số điểm phải bằng 1.0 (hiện tại: {float(total_w):.4f})."
        )

    s_skill = _to_decimal_value(skill_score, "skill_score")
    s_exp = _to_decimal_value(experience_score, "experience_score")
    s_edu = _to_decimal_value(education_score, "education_score")
    s_domain = _to_decimal_value(domain_score, "domain_score")

    score = (
        w_skill * s_skill
        + w_exp * s_exp
        + w_edu * s_edu
        + w_domain * s_domain
    ) / total_w
    clamped = max(Decimal("0"), min(Decimal("100"), score))
    return float(clamped.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _add_audit_log(
    db: AsyncSession,
    *,
    user: User,
    action: str,
    screening_id: uuid.UUID,
    old_values: dict[str, Any] | None = None,
    new_values: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user.id,
            action=action,
            entity_table="screenings",
            entity_id=screening_id,
            old_values=old_values,
            new_values=new_values,
            ip_address=ip_address[:45] if ip_address else None,
            user_agent=user_agent[:255] if user_agent else None,
        )
    )


async def record_pii_access_audit(
    db: AsyncSession,
    *,
    user: User,
    screening: Screening,
    reason: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Ghi AuditLog khi danh tính ứng viên (PII) được mở khóa hoặc xuất."""
    _add_audit_log(
        db,
        user=user,
        action="PII_DE_ANONYMIZED",
        screening_id=screening.id,
        old_values={"masked_code": screening.masked_code},
        new_values={"eventType": "PII_UNMASK", "reason": reason, "hitl_status": derive_hitl_status(screening).value,
                    "hitlVersion": get_hitl_version(screening)},
        ip_address=ip_address,
        user_agent=user_agent,
    )


async def apply_propose_review(
    db: AsyncSession,
    *,
    screening: Screening,
    actor: User,
    action: ProposeAction,
    reason: str | None = None,
    is_auto: bool = False,
    expected_version: int | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> Screening:
    """UC-06: Recruiter (Maker) sơ duyệt — Propose Shortlist hoặc Propose Reject để trình HR Manager."""
    current_status = derive_hitl_status(screening)
    if current_status in (HITLStatus.FINAL_SHORTLISTED, HITLStatus.FINAL_REJECTED):
        raise HITLError(
            409,
            "SCREENING_ALREADY_FINALIZED",
            "Hồ sơ đã được HR Manager chốt phê duyệt cuối cùng. Cần HR Manager trả lại (Return to Pending) trước khi sơ duyệt lại.",
        )

    cleaned_reason = (reason or "").strip()
    if action == ProposeAction.PROPOSE_REJECT and len(cleaned_reason) < 5:
        raise HITLError(
            422,
            "PROPOSE_REASON_REQUIRED",
            "Vui lòng nhập lý do giải trình (tối thiểu 5 ký tự) khi đề xuất loại ứng viên.",
        )

    now = utc_now()
    next_status = (
        HITLStatus.PROPOSED_SHORTLIST
        if action == ProposeAction.PROPOSE_SHORTLIST
        else HITLStatus.PROPOSED_REJECT
    )

    flags = _safe_dict(screening.flags)
    existing_proposal = flags.get("proposal") if isinstance(flags.get("proposal"), dict) else None
    if (
        current_status == next_status
        and existing_proposal
        and existing_proposal.get("action") == action.value
        and existing_proposal.get("proposed_by_id") == str(actor.id)
        and (existing_proposal.get("reason") or "") == cleaned_reason
    ):
        raise HITLError(
            409,
            "DUPLICATE_PROPOSAL",
            "Hồ sơ này đã ở trạng thái đề xuất tương ứng với cùng nội dung.",
        )

    prev_stage = screening.stage

    flags["hitl_status"] = next_status.value
    flags["proposal"] = {
        "action": action.value,
        "proposed_by_id": str(actor.id),
        "proposed_by_name": actor.full_name,
        "proposed_by_role": user_role_str(actor),
        "proposed_at": now.isoformat(),
        "reason": cleaned_reason or None,
        "is_auto": is_auto,
    }
    await _atomic_update_hitl_flags(
        db,
        screening=screening,
        flags=flags,
        expected_version=expected_version,
    )

    # Maker chỉ đề xuất — KHÔNG chốt is_shortlisted=True hay mở khóa PII cho tới khi Checker duyệt
    screening.is_shortlisted = False
    screening.is_rejected = False
    if screening.stage in (ScreeningStage.NEW, ScreeningStage.SHORTLISTED, ScreeningStage.REJECTED):
        screening.stage = ScreeningStage.SCREENED

    if cleaned_reason:
        screening.reviewer_notes = cleaned_reason
    screening.reviewed_by_id = actor.id
    screening.reviewed_at = now

    feedback = cleaned_reason or (
        "Đề xuất đưa vào Shortlist trình HR Manager duyệt."
        if action == ProposeAction.PROPOSE_SHORTLIST
        else "Đề xuất loại hồ sơ trình HR Manager duyệt."
    )
    db.add(
        HITLReview(
            screening_id=screening.id,
            reviewer_id=actor.id,
            reviewer_role=user_role_str(actor),
            action=(
                HITLAction.APPROVE_SHORTLIST
                if action == ProposeAction.PROPOSE_SHORTLIST
                else HITLAction.REJECT
            ),
            previous_stage=current_status.value,
            new_stage=next_status.value,
            original_score=float(screening.overall_score),
            adjusted_score=None,
            feedback_reason=feedback,
        )
    )
    _add_audit_log(
        db,
        user=actor,
        action=action.value,
        screening_id=screening.id,
        old_values={
            "hitl_status": current_status.value,
            "stage": prev_stage.value,
            "overall_score": float(screening.overall_score),
        },
        new_values={
            "hitl_status": next_status.value,
            "stage": screening.stage.value,
            "overall_score": float(screening.overall_score),
            "reason": feedback,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.flush()
    return screening


async def apply_draft_override(
    db: AsyncSession,
    *,
    screening: Screening,
    actor: User,
    skill_score: float,
    experience_score: float,
    education_score: float,
    domain_score: float,
    reason: str,
    expected_version: int | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> Screening:
    """UC-07: Recruiter (Maker) gửi yêu cầu Draft Override điểm kèm lý do giải trình."""
    current_status = derive_hitl_status(screening)
    if current_status in (HITLStatus.FINAL_SHORTLISTED, HITLStatus.FINAL_REJECTED):
        raise HITLError(
            409,
            "SCREENING_ALREADY_FINALIZED",
            "Không thể gửi đề xuất sửa điểm cho hồ sơ đã chốt cuối cùng.",
        )

    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 10:
        raise HITLError(
            422,
            "OVERRIDE_REASON_TOO_SHORT",
            "Lý do đề xuất sửa điểm cần tối thiểu 10 ký tự để HR Manager có đủ cơ sở thẩm định.",
        )

    bd = _safe_dict(screening.score_breakdown)
    weights = _safe_dict(bd.get("weights_used"))
    try:
        proposed_overall = calculate_weighted_overall(
            skill_score=skill_score,
            experience_score=experience_score,
            education_score=education_score,
            domain_score=domain_score,
            weights=weights,
        )
    except ValueError as exc:
        raise HITLError(422, "INVALID_SCORING_WEIGHTS", str(exc)) from exc

    original_scores = {
        "skill_score": round(float(screening.skill_score), 2),
        "experience_score": round(float(screening.experience_score), 2),
        "education_score": round(float(screening.education_score), 2),
        "domain_score": round(float(screening.domain_score), 2),
        "overall_score": round(float(screening.overall_score), 2),
    }
    proposed_scores = {
        "skill_score": round(float(skill_score), 2),
        "experience_score": round(float(experience_score), 2),
        "education_score": round(float(education_score), 2),
        "domain_score": round(float(domain_score), 2),
        "overall_score": proposed_overall,
    }
    if all(
        abs(proposed_scores[k] - original_scores[k]) < 1e-4
        for k in ("skill_score", "experience_score", "education_score", "domain_score")
    ):
        raise HITLError(
            422,
            "OVERRIDE_SCORES_UNCHANGED",
            "Điểm đề xuất phải thay đổi ít nhất 1 trụ cột so với điểm hiện tại.",
        )

    now = utc_now()
    flags = _safe_dict(screening.flags)
    flags["draft_override"] = {
        "status": "pending",
        "requested_by_id": str(actor.id),
        "requested_by_name": actor.full_name,
        "requested_by_role": user_role_str(actor),
        "requested_at": now.isoformat(),
        "original_scores": original_scores,
        "proposed_scores": proposed_scores,
        "reason": cleaned_reason,
        "decided_by_id": None,
        "decided_by_name": None,
        "decided_at": None,
        "decision_notes": None,
    }
    if "hitl_status" not in flags:
        flags["hitl_status"] = current_status.value
    await _atomic_update_hitl_flags(
        db,
        screening=screening,
        flags=flags,
        expected_version=expected_version,
    )

    db.add(
        HITLReview(
            screening_id=screening.id,
            reviewer_id=actor.id,
            reviewer_role=user_role_str(actor),
            action=HITLAction.OVERRIDE_SCORE,
            previous_stage=current_status.value,
            new_stage=f"{current_status.value}:override_pending",
            original_score=original_scores["overall_score"],
            adjusted_score=proposed_overall,
            feedback_reason=cleaned_reason,
        )
    )
    _add_audit_log(
        db,
        user=actor,
        action="DRAFT_OVERRIDE_SUBMITTED",
        screening_id=screening.id,
        old_values=original_scores,
        new_values={**proposed_scores, "reason": cleaned_reason},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.flush()
    return screening


async def apply_override_decision(
    db: AsyncSession,
    *,
    screening: Screening,
    checker: User,
    decision: OverrideDecision,
    notes: str | None = None,
    expected_version: int | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> Screening:
    """UC-12: HR Manager (Checker) duyệt hoặc bác bỏ đề xuất sửa điểm."""
    if not is_checker(checker):
        raise HITLError(
            403,
            "CHECKER_ROLE_REQUIRED",
            "Chỉ HR Manager hoặc Admin mới có quyền duyệt / bác bỏ đề xuất sửa điểm.",
        )

    ov = get_draft_override(screening)
    if not ov or ov.get("status") != "pending":
        raise HITLError(
            409,
            "NO_PENDING_OVERRIDE",
            "Hồ sơ này không có đề xuất sửa điểm nào đang chờ duyệt.",
        )

    # Separation of Duties (Checker != Maker)
    requester_id = ov.get("requested_by_id")
    if requester_id and str(checker.id) == str(requester_id):
        raise HITLError(
            403,
            "SELF_APPROVAL_FORBIDDEN",
            "Nguyên tắc phân tách nhiệm vụ (Maker-Checker): Người gửi đề xuất sửa điểm không được tự phê duyệt hoặc bác bỏ đề xuất của chính mình.",
        )

    cleaned_notes = (notes or "").strip()
    if decision == OverrideDecision.REJECT and len(cleaned_notes) < 5:
        raise HITLError(
            422,
            "DECISION_NOTES_REQUIRED",
            "Vui lòng ghi rõ lý do khi bác bỏ đề xuất sửa điểm (tối thiểu 5 ký tự).",
        )

    now = utc_now()
    current_status = derive_hitl_status(screening)
    proposed = _safe_dict(ov.get("proposed_scores"))
    original = _safe_dict(ov.get("original_scores"))

    flags = _safe_dict(screening.flags)
    ov["status"] = "approved" if decision == OverrideDecision.APPROVE else "rejected"
    ov["decided_by_id"] = str(checker.id)
    ov["decided_by_name"] = checker.full_name
    ov["decided_at"] = now.isoformat()
    ov["decision_notes"] = cleaned_notes or None
    flags["draft_override"] = ov
    await _atomic_update_hitl_flags(
        db,
        screening=screening,
        flags=flags,
        expected_version=expected_version,
    )

    if decision == OverrideDecision.APPROVE:
        bd = _safe_dict(screening.score_breakdown)
        if "original_ai_scores" not in bd:
            bd["original_ai_scores"] = {
                "skill_score": round(float(screening.skill_score), 2),
                "experience_score": round(float(screening.experience_score), 2),
                "education_score": round(float(screening.education_score), 2),
                "domain_score": round(float(screening.domain_score), 2),
                "overall_score": round(float(screening.overall_score), 2),
            }
        new_skill = float(proposed.get("skill_score", screening.skill_score))
        new_exp = float(proposed.get("experience_score", screening.experience_score))
        new_edu = float(proposed.get("education_score", screening.education_score))
        new_domain = float(proposed.get("domain_score", screening.domain_score))
        new_overall = float(proposed.get("overall_score", screening.overall_score))

        screening.skill_score = new_skill
        screening.experience_score = new_exp
        screening.education_score = new_edu
        screening.overall_score = new_overall
        screening.ai_verdict = _derive_verdict_from_score(
            new_overall, knockout_passed=screening.knockout_passed
        )

        bd["skill_score"] = new_skill
        bd["experience_score"] = new_exp
        bd["education_score"] = new_edu
        bd["domain_score"] = new_domain
        bd["overall_score"] = new_overall
        bd["score_overridden"] = True
        bd["overridden_by"] = checker.full_name
        bd["overridden_at"] = now.isoformat()
        screening.score_breakdown = bd

        await rerank_campaign_screenings(db, screening.job_id)

    db.add(
        HITLReview(
            screening_id=screening.id,
            reviewer_id=checker.id,
            reviewer_role=user_role_str(checker),
            action=HITLAction.OVERRIDE_SCORE,
            previous_stage=f"{current_status.value}:override_pending",
            new_stage=(
                f"{current_status.value}:override_approved"
                if decision == OverrideDecision.APPROVE
                else f"{current_status.value}:override_rejected"
            ),
            original_score=float(original.get("overall_score", screening.overall_score)),
            adjusted_score=(
                float(proposed.get("overall_score", screening.overall_score))
                if decision == OverrideDecision.APPROVE
                else None
            ),
            feedback_reason=cleaned_notes
            or (
                "HR Manager đã phê duyệt đề xuất sửa điểm."
                if decision == OverrideDecision.APPROVE
                else "HR Manager đã bác bỏ đề xuất sửa điểm."
            ),
        )
    )
    _add_audit_log(
        db,
        user=checker,
        action="OVERRIDE_APPROVED" if decision == OverrideDecision.APPROVE else "OVERRIDE_REJECTED",
        screening_id=screening.id,
        old_values=original,
        new_values={
            "decision": decision.value,
            "applied_scores": proposed if decision == OverrideDecision.APPROVE else original,
            "notes": cleaned_notes or None,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.flush()
    return screening


async def apply_final_gate_decision(
    db: AsyncSession,
    *,
    screening: Screening,
    checker: User,
    decision: FinalGateDecision,
    reason: str | None = None,
    expected_version: int | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> Screening:
    """UC-13: HR Manager (Checker) bấm chốt phê duyệt cuối cùng (Final HITL Gate).

    - FINAL_SHORTLISTED -> stage=shortlisted, is_shortlisted=True, mở khóa PII.
    - FINAL_REJECTED -> stage=rejected, is_rejected=True, khóa PII.
    - RETURN_TO_PENDING -> stage=screened, trả lại Recruiter kèm nhận xét.
    """
    if not is_checker(checker):
        raise HITLError(
            403,
            "CHECKER_ROLE_REQUIRED",
            "Chỉ HR Manager hoặc Admin mới có quyền chốt phê duyệt cuối cùng (Final HITL Gate).",
        )

    if decision in (FinalGateDecision.FINAL_SHORTLISTED, FinalGateDecision.FINAL_REJECTED) and has_pending_override(
        screening
    ):
        raise HITLError(
            409,
            "PENDING_OVERRIDE_UNRESOLVED",
            "Hồ sơ đang có đề xuất sửa điểm chờ duyệt. Vui lòng duyệt hoặc bác bỏ đề xuất sửa điểm trước khi chốt kết quả cuối cùng.",
        )

    prev_status = derive_hitl_status(screening)
    if decision == FinalGateDecision.FINAL_SHORTLISTED and prev_status == HITLStatus.FINAL_SHORTLISTED:
        raise HITLError(
            409,
            "ALREADY_FINAL_SHORTLISTED",
            "Hồ sơ này đã được chốt phê duyệt Shortlist (FINAL_SHORTLISTED) trước đó.",
        )
    if decision == FinalGateDecision.FINAL_REJECTED and prev_status == HITLStatus.FINAL_REJECTED:
        raise HITLError(
            409,
            "ALREADY_FINAL_REJECTED",
            "Hồ sơ này đã được chốt loại (FINAL_REJECTED) trước đó.",
        )
    if (
        decision == FinalGateDecision.RETURN_TO_PENDING
        and prev_status in (HITLStatus.PENDING_REVIEW, HITLStatus.RETURNED_TO_PENDING)
        and not has_pending_override(screening)
    ):
        raise HITLError(
            409,
            "INVALID_HITL_TRANSITION",
            "Hồ sơ đang ở hàng đợi sơ duyệt, không thể trả lại (Return to Pending).",
        )

    flags = _safe_dict(screening.flags)
    proposal = flags.get("proposal") if isinstance(flags.get("proposal"), dict) else None
    if (
        proposal
        and proposal.get("proposed_by_id") == str(checker.id)
        and not proposal.get("is_auto")
        and user_role_str(checker) != UserRole.ADMIN.value
    ):
        raise HITLError(
            403,
            "SELF_APPROVAL_FORBIDDEN",
            "Nguyên tắc phân tách nhiệm vụ (Maker-Checker): Người sơ duyệt (Maker) không được tự chốt phê duyệt cuối (Checker) trên cùng một hồ sơ.",
        )

    cleaned_reason = (reason or "").strip()
    if decision in (FinalGateDecision.FINAL_REJECTED, FinalGateDecision.RETURN_TO_PENDING) and len(cleaned_reason) < 5:
        raise HITLError(
            422,
            "FINAL_DECISION_REASON_REQUIRED",
            "Vui lòng nhập lý do / phản hồi (tối thiểu 5 ký tự) khi loại hoặc trả lại hồ sơ.",
        )

    now = utc_now()
    prev_stage = screening.stage

    if decision == FinalGateDecision.FINAL_SHORTLISTED:
        next_status = HITLStatus.FINAL_SHORTLISTED
        next_stage = ScreeningStage.SHORTLISTED
        next_shortlisted = True
        next_rejected = False
        review_action = HITLAction.APPROVE_SHORTLIST
        default_msg = "HR Manager đã chốt phê duyệt Shortlist và mở khóa thông tin ứng viên."
    elif decision == FinalGateDecision.FINAL_REJECTED:
        next_status = HITLStatus.FINAL_REJECTED
        next_stage = ScreeningStage.REJECTED
        next_shortlisted = False
        next_rejected = True
        review_action = HITLAction.REJECT
        default_msg = "HR Manager đã chốt loại hồ sơ."
    else:
        next_status = HITLStatus.RETURNED_TO_PENDING
        next_stage = ScreeningStage.SCREENED
        next_shortlisted = False
        next_rejected = False
        review_action = HITLAction.REQUEST_REASSESSMENT
        default_msg = "HR Manager đã trả lại hồ sơ để Recruiter thẩm định lại."

    flags["hitl_status"] = next_status.value
    flags["final_decision"] = {
        "decision": decision.value,
        "decided_by_id": str(checker.id),
        "decided_by_name": checker.full_name,
        "decided_at": now.isoformat(),
        "reason": cleaned_reason or None,
    }
    await _atomic_update_hitl_flags(
        db,
        screening=screening,
        flags=flags,
        expected_version=expected_version,
    )
    screening.stage = next_stage
    screening.is_shortlisted = next_shortlisted
    screening.is_rejected = next_rejected
    screening.reviewed_by_id = checker.id
    screening.reviewed_at = now
    if cleaned_reason:
        screening.reviewer_notes = cleaned_reason

    feedback = cleaned_reason or default_msg
    db.add(
        HITLReview(
            screening_id=screening.id,
            reviewer_id=checker.id,
            reviewer_role=user_role_str(checker),
            action=review_action,
            previous_stage=prev_status.value,
            new_stage=next_status.value,
            original_score=float(screening.overall_score),
            adjusted_score=None,
            feedback_reason=feedback,
        )
    )
    _add_audit_log(
        db,
        user=checker,
        action=decision.value,
        screening_id=screening.id,
        old_values={
            "hitl_status": prev_status.value,
            "stage": prev_stage.value,
            "overall_score": float(screening.overall_score),
        },
        new_values={
            "hitl_status": next_status.value,
            "stage": screening.stage.value,
            "is_shortlisted": screening.is_shortlisted,
            "overall_score": float(screening.overall_score),
            "reason": feedback,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    if decision == FinalGateDecision.FINAL_SHORTLISTED:
        _add_audit_log(db, user=checker, action="PII_DE_ANONYMIZED", screening_id=screening.id,
                       new_values={"eventType": "PII_ELIGIBILITY_GRANTED", "hitl_status": next_status.value,
                                   "reason": "final_shortlisted_pii_unlocked"},
                       ip_address=ip_address, user_agent=user_agent)
    from src.services.interview_jobs import on_final_decision

    await on_final_decision(db, screening, checker.id)
    await db.flush()
    return screening


def mask_filename(masked_code: str, original_filename: str) -> str:
    """Ẩn tên file gốc ở tầng API khi Blind Mode bật để không rò rỉ họ tên ứng viên qua network payload."""
    code = masked_code or "UNKNOWN"
    fname = original_filename or ""
    dot = fname.rfind(".")
    ext = fname[dot:].lower() if dot > 0 and len(fname) - dot <= 8 else ".pdf"
    return f"CV_{code}{ext}"


async def withdraw_draft_override(
    db: AsyncSession,
    *,
    screening: Screening,
    actor: User,
    expected_version: int | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> Screening:
    """UC-07: Recruiter (người gửi) hoặc Checker rút lại đề xuất sửa điểm đang chờ duyệt."""
    ov = get_draft_override(screening)
    if not ov or ov.get("status") != "pending":
        raise HITLError(
            409,
            "NO_PENDING_OVERRIDE",
            "Không có đề xuất sửa điểm nào đang chờ duyệt để rút lại.",
        )

    requester_id = ov.get("requested_by_id")
    if not is_checker(actor) and requester_id and str(actor.id) != str(requester_id):
        raise HITLError(
            403,
            "OVERRIDE_WITHDRAW_FORBIDDEN",
            "Chỉ người đã gửi đề xuất sửa điểm hoặc HR Manager mới có quyền rút lại.",
        )

    current_status = derive_hitl_status(screening)
    flags = _safe_dict(screening.flags)
    flags.pop("draft_override", None)
    await _atomic_update_hitl_flags(
        db,
        screening=screening,
        flags=flags,
        expected_version=expected_version,
    )

    db.add(
        HITLReview(
            screening_id=screening.id,
            reviewer_id=actor.id,
            reviewer_role=user_role_str(actor),
            action=HITLAction.OVERRIDE_SCORE,
            previous_stage=f"{current_status.value}:override_pending",
            new_stage=current_status.value,
            original_score=float(screening.overall_score),
            adjusted_score=None,
            feedback_reason="Đã rút lại đề xuất sửa điểm trước khi HR Manager phê duyệt.",
        )
    )
    _add_audit_log(
        db,
        user=actor,
        action="DRAFT_OVERRIDE_WITHDRAWN",
        screening_id=screening.id,
        old_values=ov,
        new_values={"status": "withdrawn"},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.flush()
    return screening


async def fetch_hitl_history(db: AsyncSession, screening_id: uuid.UUID) -> list[HITLReview]:
    """Lấy toàn bộ lịch sử HITL (Maker & Checker) của một hồ sơ sàng lọc, mới nhất lên đầu."""
    stmt = (
        select(HITLReview)
        .options(joinedload(HITLReview.reviewer))
        .where(HITLReview.screening_id == screening_id)
        .order_by(HITLReview.created_at.desc())
    )
    return list((await db.execute(stmt)).unique().scalars().all())
