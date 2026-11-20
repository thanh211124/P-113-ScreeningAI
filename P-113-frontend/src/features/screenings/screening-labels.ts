import type { AIVerdict, ScreeningStage } from '@/types/api'

export const VERDICT_META: Record<
  AIVerdict,
  { label: string; shortLabel: string; className: string }
> = {
  strong_match: {
    label: 'Phù hợp cao (Strong Match)',
    shortLabel: 'Strong Match',
    className: 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-300',
  },
  potential_match: {
    label: 'Tiềm năng (Potential)',
    shortLabel: 'Potential',
    className: 'border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-300',
  },
  not_fit: {
    label: 'Không phù hợp (Not Fit)',
    shortLabel: 'Not Fit',
    className: 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/60 dark:text-rose-300',
  },
  uncertain: {
    label: 'Cần xem xét (Uncertain)',
    shortLabel: 'Uncertain',
    className: 'border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300',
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

export const ENGINE_LABELS: Record<string, string> = {
  hybrid_llm: 'Hybrid AI (Stage 1 + LLM)',
  stage1_short_circuit: 'Stage 1 Gate (0 Token)',
  deterministic_fallback: 'Rule-based Fallback',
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
