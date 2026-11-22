import { ArrowRight, History, ShieldCheck, UserCheck } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { HITL_ACTION_LABELS } from '@/features/screenings/screening-labels'
import { formatDateTime } from '@/lib/format'
import type { HITLReviewItem } from '@/types/api'

interface HitlHistoryTimelineProps {
  items: HITLReviewItem[]
}

const ROLE_LABELS: Record<string, string> = {
  recruiter: 'Recruiter (Maker)',
  hr_manager: 'HR Manager (Checker)',
  admin: 'Admin (Checker)',
}

const STAGE_READABLE: Record<string, string> = {
  pending_review: 'Chờ sơ duyệt',
  proposed_shortlist: 'Đề xuất Shortlist',
  proposed_reject: 'Đề xuất Loại',
  final_shortlisted: 'Chốt Shortlist',
  final_rejected: 'Chốt Loại',
  returned_to_pending: 'Trả lại sơ duyệt',
}

function formatStageTag(raw: string): string {
  if (raw.endsWith(':override_pending')) return 'Chờ duyệt sửa điểm'
  if (raw.endsWith(':override_approved')) return 'Đã duyệt sửa điểm'
  if (raw.endsWith(':override_rejected')) return 'Bác bỏ sửa điểm'
  return STAGE_READABLE[raw] ?? raw
}

export default function HitlHistoryTimeline({ items }: HitlHistoryTimelineProps) {
  if (items.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed p-6 text-center text-xs text-muted-foreground">
        <History className="size-6 opacity-60" />
        <p>Chưa có thao tác sơ duyệt, sửa điểm hay phê duyệt nào cho hồ sơ này.</p>
      </div>
    )
  }

  return (
    <ol className="space-y-3">
      {items.map((item) => {
        const isCheckerRole = item.reviewerRole === 'hr_manager' || item.reviewerRole === 'admin'
        return (
          <li key={item.id} className="rounded-lg border bg-card p-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {isCheckerRole ? (
                  <ShieldCheck className="size-3.5 text-primary" />
                ) : (
                  <UserCheck className="size-3.5 text-muted-foreground" />
                )}
                <span className="font-semibold text-foreground">{item.reviewerName}</span>
                <Badge variant={isCheckerRole ? 'default' : 'secondary'} className="h-5 px-1.5 text-[10px]">
                  {ROLE_LABELS[item.reviewerRole] ?? item.reviewerRole}
                </Badge>
              </div>
              <span className="text-[11px] text-muted-foreground">{formatDateTime(item.createdAt)}</span>
            </div>

            <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
              <Badge variant="outline" className="font-medium">
                {HITL_ACTION_LABELS[item.action] ?? item.action}
              </Badge>
              <span className="text-muted-foreground">{formatStageTag(item.previousStage)}</span>
              <ArrowRight className="size-3 text-muted-foreground" />
              <span className="font-medium text-foreground">{formatStageTag(item.newStage)}</span>
              {item.adjustedScore != null && (
                <Badge variant="secondary" className="ml-auto font-mono text-[10px]">
                  Điểm: {item.originalScore.toFixed(1)} → {item.adjustedScore.toFixed(1)}
                </Badge>
              )}
            </div>

            {item.feedbackReason && (
              <p className="mt-2 rounded-md bg-muted/40 px-2.5 py-2 leading-relaxed text-foreground">
                {item.feedbackReason}
              </p>
            )}
          </li>
        )
      })}
    </ol>
  )
}
