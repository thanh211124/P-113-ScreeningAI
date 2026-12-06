import { Badge } from '@/components/ui/badge'
import { VERDICT_META } from '@/features/screenings/screening-labels'
import type { AIVerdict } from '@/types/api'

interface VerdictBadgeProps {
  verdict: AIVerdict
  compact?: boolean
}

export default function VerdictBadge({ verdict, compact = false }: VerdictBadgeProps) {
  const meta = VERDICT_META[verdict] ?? VERDICT_META.uncertain
  return (
    <Badge variant="outline" className={meta.className}>
      {compact ? meta.shortLabel : meta.label}
    </Badge>
  )
}
