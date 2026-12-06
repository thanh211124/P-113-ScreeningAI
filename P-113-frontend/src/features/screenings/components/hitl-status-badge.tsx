import {
  CheckCircle2,
  Clock,
  RotateCcw,
  Send,
  ThumbsDown,
  XCircle,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { HITL_STATUS_META } from '@/features/screenings/screening-labels'
import { cn } from '@/lib/utils'
import type { HITLStatus } from '@/types/api'

interface HitlStatusBadgeProps {
  status: HITLStatus
  compact?: boolean
  className?: string
}

const ICONS: Record<HITLStatus, typeof Clock> = {
  pending_review: Clock,
  proposed_shortlist: Send,
  proposed_reject: ThumbsDown,
  final_shortlisted: CheckCircle2,
  final_rejected: XCircle,
  returned_to_pending: RotateCcw,
}

export default function HitlStatusBadge({ status, compact = false, className }: HitlStatusBadgeProps) {
  const meta = HITL_STATUS_META[status] ?? HITL_STATUS_META.pending_review
  const Icon = ICONS[status] ?? Clock

  return (
    <Badge variant="outline" className={cn('gap-1 font-medium whitespace-nowrap', meta.className, className)}>
      <Icon className="size-3 shrink-0" />
      <span>{compact ? meta.shortLabel : meta.label}</span>
    </Badge>
  )
}
