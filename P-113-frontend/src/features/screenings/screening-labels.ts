import type {
  AIVerdict,
  BatchContextMode,
  BatchContextStatus,
  CertificateCheckStatus,
  CertificateRequirementStatus,
  HITLStatus,
  ScreeningStage,
} from '@/types/api'

export const CERT_CHECK_STATUS_META: Record<CertificateCheckStatus, { label: string; className: string }> = {
  verified: {
    label: 'Đúng chủ sở hữu',
    className:
      'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-300',
  },
  unconfirmed: {
    label: 'Chưa xác minh',
    className:
      'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
  },
  name_mismatch: {
    label: 'Sai tên — đã loại',
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/60 dark:text-rose-300',
  },
  unreadable: {
    label: 'Không đọc được',
    className:
      'border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300',
  },
}

export const CERT_REQUIREMENT_STATUS_META: Record<CertificateRequirementStatus, { label: string; className: string }> = {
  met: { label: 'Đạt', className: CERT_CHECK_STATUS_META.verified.className },
  needs_review: { label: 'Cần kiểm tra', className: CERT_CHECK_STATUS_META.unconfirmed.className },
  score_below: { label: 'Điểm thấp', className: CERT_CHECK_STATUS_META.name_mismatch.className },
  mentioned_in_cv: { label: 'Chỉ nhắc trong CV', className: CERT_CHECK_STATUS_META.unconfirmed.className },
  missing: { label: 'Thiếu', className: CERT_CHECK_STATUS_META.name_mismatch.className },
}

export const CERT_IDENTIFIER_LABELS: Record<string, string> = {
  name: 'họ tên',
  email: 'email',
  phone: 'SĐT',
  dob: 'ngày sinh',
}

export const VERDICT_META: Record<
  AIVerdict,
  { label: string; shortLabel: string; className: string }
> = {
  strong_match: {
    label: 'Phù hợp cao (Strong Match)',
    shortLabel: 'Strong Match',
    className:
      'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-300',
  },
  potential_match: {
    label: 'Tiềm năng (Potential)',
    shortLabel: 'Potential',
    className:
      'border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-300',
  },
  not_fit: {
    label: 'Không phù hợp (Not Fit)',
    shortLabel: 'Not Fit',
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/60 dark:text-rose-300',
  },
  uncertain: {
    label: 'Cần xem xét (Uncertain)',
    shortLabel: 'Uncertain',
    className:
      'border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300',
  },
}

export const HITL_STATUS_META: Record<
  HITLStatus,
  { label: string; shortLabel: string; className: string }
> = {
  pending_review: {
    label: 'Chờ sơ duyệt',
    shortLabel: 'Chờ sơ duyệt',
    className:
      'border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300',
  },
  proposed_shortlist: {
    label: 'Đề xuất Shortlist (Chờ HR Manager)',
    shortLabel: 'Đề xuất Shortlist',
    className:
      'border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900 dark:bg-sky-950/50 dark:text-sky-300',
  },
  proposed_reject: {
    label: 'Đề xuất Loại (Chờ HR Manager)',
    shortLabel: 'Đề xuất Loại',
    className:
      'border-orange-200 bg-orange-50 text-orange-700 dark:border-orange-900 dark:bg-orange-950/50 dark:text-orange-300',
  },
  final_shortlisted: {
    label: 'Pass vòng CV (Shortlist)',
    shortLabel: 'Pass vòng CV',
    className:
      'border-emerald-300 bg-emerald-600/10 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300',
  },
  final_rejected: {
    label: 'Đã chốt Loại (Final)',
    shortLabel: 'Chốt Loại',
    className:
      'border-rose-300 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/60 dark:text-rose-300',
  },
  returned_to_pending: {
    label: 'Trả lại sơ duyệt (HR Manager)',
    shortLabel: 'Trả lại',
    className:
      'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-300',
  },
}

export const WARNING_FLAG_META: Record<string, { label: string; shortLabel: string; className: string }> = {
  knockout_failed: {
    label: 'Loại Vòng 1 (Hard Gate)',
    shortLabel: 'Loại Gate',
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-300',
  },
  date_overlap: {
    label: 'Chồng lấn thời gian công tác',
    shortLabel: 'Trùng timeline',
    className:
      'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
  },
  employment_gap: {
    label: 'Khoảng trống việc làm kéo dài',
    shortLabel: 'Gap việc làm',
    className:
      'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
  },
  salary_exceeded: {
    label: 'Kỳ vọng lương vượt ngân sách JD',
    shortLabel: 'Vượt lương',
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-300',
  },
  pending_override: {
    label: 'Đang chờ duyệt sửa điểm (Draft Override)',
    shortLabel: 'Chờ duyệt điểm',
    className:
      'border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-900 dark:bg-violet-950/50 dark:text-violet-300',
  },
  certificate_issue: {
    label: 'Chứng chỉ cần kiểm tra (sai tên / hết hạn / thiếu bắt buộc)',
    shortLabel: 'Chứng chỉ',
    className:
      'border-orange-200 bg-orange-50 text-orange-700 dark:border-orange-900 dark:bg-orange-950/50 dark:text-orange-300',
  },
  anomaly_other: {
    label: 'Cảnh báo bất thường khác',
    shortLabel: 'Bất thường',
    className:
      'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
  },
}

export const STAGE_LABELS: Record<ScreeningStage, string> = {
  new: 'Mới tiếp nhận',
  screened: 'Đã sàng lọc',
  shortlisted: 'Trong Shortlist',
  rejected: 'Đã loại',
  interview_scheduled: 'Hẹn phỏng vấn',
  hired: 'Đã tuyển',
}

export const HITL_ACTION_LABELS: Record<string, string> = {
  approve_shortlist: 'Đề xuất / Chốt Shortlist',
  reject: 'Đề xuất / Chốt Loại',
  override_score: 'Đề xuất / Duyệt sửa điểm',
  request_reassessment: 'Trả lại sơ duyệt',
}

export const ENGINE_LABELS: Record<string, string> = {
  hybrid_llm: 'Hybrid AI (Stage 1 + LLM)',
  stage1_short_circuit: 'Stage 1 Gate (0 Token)',
  deterministic_fallback: 'Rule-based Fallback',
}

export const BATCH_CONTEXT_MODE_LABELS: Record<BatchContextMode, string> = {
  prefer: 'Ưu tiên (Soft Filter)',
  strict: 'Lọc bắt buộc (Strict Filter)',
}

export const BATCH_CONTEXT_FILTER_LABELS: Record<BatchContextStatus, string> = {
  matched: 'Đạt điều kiện batch',
  unmatched: 'Chưa đạt điều kiện batch',
  unverified: 'Chưa xác minh (Fallback)',
  skipped: 'Bỏ qua (Loại Vòng 1)',
}

export function getBatchContextBadgeMeta(
  status: BatchContextStatus,
  mode?: BatchContextMode | null,
): { label: string; shortLabel: string; className: string } {
  if (status === 'matched') {
    return {
      label: 'Đạt điều kiện batch',
      shortLabel: 'Đạt batch',
      className:
        'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-300',
    }
  }
  if (status === 'unverified' || status === 'skipped') {
    return {
      label:
        status === 'skipped'
          ? 'Bỏ qua điều kiện batch (Loại Vòng 1)'
          : 'Chưa xác minh điều kiện batch (AI fallback)',
      shortLabel: status === 'skipped' ? 'Batch: bỏ qua' : 'Batch: chưa xác minh',
      className:
        'border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300',
    }
  }
  if (mode === 'strict') {
    return {
      label: 'Không đạt điều kiện batch (Strict — chặn lọc tự động)',
      shortLabel: 'Không đạt batch',
      className:
        'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/60 dark:text-rose-300',
    }
  }
  return {
    label: 'Chưa đạt điều kiện ưu tiên của batch',
    shortLabel: 'Chưa đạt batch',
    className:
      'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
  }
}

export function formatScoreColor(score: number): string {
  if (score >= 80) return 'text-emerald-600 dark:text-emerald-400'
  if (score >= 65) return 'text-amber-600 dark:text-amber-400'
  return 'text-rose-600 dark:text-rose-400'
}

export function formatBarColor(score: number): string {
  if (score >= 80) return 'bg-emerald-500'
  if (score >= 65) return 'bg-amber-500'
  return 'bg-rose-500'
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

/** Ẩn tên file gốc khi bật Blind Mode để tránh lộ họ tên ứng viên trong tên file CV. */
export function maskFilenameForBlindMode(maskedCode: string, originalFilename: string): string {
  const dotIdx = originalFilename.lastIndexOf('.')
  const ext = dotIdx > 0 ? originalFilename.slice(dotIdx).toLowerCase() : '.pdf'
  return `CV_${maskedCode}${ext}`
}
