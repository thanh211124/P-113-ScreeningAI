import { BriefcaseBusiness, CheckCircle2, GraduationCap } from 'lucide-react'
import { Skeleton } from '@/components/ui/skeleton'
import { WEIGHT_LABELS } from '@/features/campaigns/campaign-labels'
import { useScoringModes } from '@/hooks/use-campaigns'
import { cn } from '@/lib/utils'
import type { ScoringMode } from '@/types/api'

interface ScoringModePickerProps {
  value: ScoringMode | undefined
  onChange: (mode: ScoringMode) => void
  disabled?: boolean
  invalid?: boolean
}

const ICONS: Record<ScoringMode, typeof BriefcaseBusiness> = {
  experienced: BriefcaseBusiness,
  ojt: GraduationCap,
}

export default function ScoringModePicker({ value, onChange, disabled, invalid }: ScoringModePickerProps) {
  const { data: modes, isLoading, isError } = useScoringModes()

  if (isLoading) {
    return (
      <div className="grid gap-3 sm:grid-cols-2">
        <Skeleton className="h-40" />
        <Skeleton className="h-40" />
      </div>
    )
  }
  if (isError || !modes) {
    return <p className="text-sm text-destructive">Không tải được danh sách chế độ chấm điểm.</p>
  }

  return (
    <div role="radiogroup" aria-invalid={invalid} className="grid gap-3 sm:grid-cols-2">
      {modes.map((m) => {
        const Icon = ICONS[m.mode]
        const selected = value === m.mode
        return (
          <button
            key={m.mode}
            type="button"
            role="radio"
            aria-checked={selected}
            disabled={disabled}
            onClick={() => onChange(m.mode)}
            className={cn(
              'relative flex flex-col gap-3 rounded-lg border p-4 text-left transition-colors',
              'hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
              'disabled:cursor-not-allowed disabled:opacity-60',
              selected ? 'border-primary bg-primary/5' : 'border-border',
              invalid && !value && 'border-destructive',
            )}
          >
            {selected && <CheckCircle2 className="absolute right-3 top-3 size-4 text-primary" />}
            <div className="flex items-center gap-2">
              <Icon className="size-4 text-primary" />
              <span className="font-semibold text-sm">{m.label}</span>
            </div>
            <p className="text-xs text-muted-foreground leading-relaxed">{m.description}</p>
            <div className="space-y-1.5">
              {Object.entries(m.weights).map(([key, weight]) => (
                <div key={key} className="flex items-center gap-2 text-xs">
                  <span className="w-28 shrink-0 text-muted-foreground">{WEIGHT_LABELS[key] ?? key}</span>
                  <div className="h-1.5 flex-1 rounded-full bg-muted">
                    <div className="h-full rounded-full bg-primary" style={{ width: `${weight * 100}%` }} />
                  </div>
                  <span className="w-9 text-right tabular-nums">{Math.round(weight * 100)}%</span>
                </div>
              ))}
            </div>
            {!m.experienceIsHardFilter && (
              <p className="text-xs text-muted-foreground">Không loại hồ sơ vì thiếu số năm kinh nghiệm.</p>
            )}
          </button>
        )
      })}
    </div>
  )
}
