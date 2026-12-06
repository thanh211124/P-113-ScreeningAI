import type { ReactNode } from 'react'
import { Info, type LucideIcon } from 'lucide-react'
import { cn } from '@/lib/utils'

export type PurpleGradientVariant = 'coral' | 'blue' | 'teal' | 'purple'

const GRADIENT_CLASSES: Record<PurpleGradientVariant, string> = {
  coral: 'bg-gradient-to-r from-[#ffbf96] via-[#fe9496] to-[#fe7096] shadow-[0_8px_24px_-6px_rgba(254,112,150,0.45)]',
  blue: 'bg-gradient-to-r from-[#90caf9] via-[#3da5f4] to-[#047edf] shadow-[0_8px_24px_-6px_rgba(4,126,223,0.4)]',
  teal: 'bg-gradient-to-r from-[#84d9d2] via-[#3bd2bf] to-[#07cdae] shadow-[0_8px_24px_-6px_rgba(7,205,174,0.4)]',
  purple: 'bg-gradient-to-r from-[#da8cff] via-[#b66dff] to-[#9a55ff] shadow-[0_8px_24px_-6px_rgba(154,85,255,0.45)]',
}

export function PurplePageHeader({
  icon: Icon,
  title,
  breadcrumb = 'Overview',
  actions,
}: {
  icon: LucideIcon
  title: string
  breadcrumb?: string
  actions?: ReactNode
}) {
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-3">
        <span className="flex size-9 items-center justify-center rounded-lg bg-gradient-to-br from-[#da8cff] to-[#9a55ff] text-white shadow-md shadow-[#b66dff]/40">
          <Icon className="size-4.5" />
        </span>
        <h1 className="text-[19px] font-bold tracking-tight text-[#343a40] dark:text-slate-100">
          {title}
        </h1>
      </div>

      <div className="flex items-center gap-3">
        {actions}
        <div className="flex items-center gap-1.5 text-xs font-medium text-[#6c7293] dark:text-slate-400">
          <span>{breadcrumb}</span>
          <Info className="size-3.5 text-[#b66dff]" />
        </div>
      </div>
    </div>
  )
}

export function PurpleGradientCard({
  variant,
  title,
  value,
  subtitle,
  icon: Icon,
  className,
}: {
  variant: PurpleGradientVariant
  title: string
  value: string
  subtitle: string
  icon: LucideIcon
  className?: string
}) {
  return (
    <div
      className={cn(
        'relative overflow-hidden rounded-xl p-6 text-white transition-transform duration-200 hover:-translate-y-0.5',
        GRADIENT_CLASSES[variant],
        className,
      )}
    >
      {/* Decorative Overlapping Translucent Circles (Signature Purple Admin style) */}
      <div className="pointer-events-none absolute -right-8 -top-6 size-40 rounded-full bg-white/20" />
      <div className="pointer-events-none absolute -bottom-12 right-6 size-44 rounded-full bg-white/20" />

      <div className="relative z-10 flex items-center justify-between">
        <span className="text-[15px] font-medium tracking-wide text-white/95">{title}</span>
        <Icon className="size-5 text-white/90" />
      </div>

      <div className="relative z-10 mt-3 text-[28px] font-bold leading-tight tracking-tight">
        {value}
      </div>

      <div className="relative z-10 mt-6 text-[13px] font-medium text-white/90">{subtitle}</div>
    </div>
  )
}

export function PurpleSurfaceCard({
  title,
  subtitle,
  headerRight,
  children,
  className,
  contentClassName,
}: {
  title?: string
  subtitle?: string
  headerRight?: ReactNode
  children: ReactNode
  className?: string
  contentClassName?: string
}) {
  return (
    <div
      className={cn(
        'rounded-xl bg-white p-6 shadow-[0_2px_16px_rgba(154,85,255,0.06)] dark:bg-[#191c24] dark:shadow-none dark:ring-1 dark:ring-slate-800',
        className,
      )}
    >
      {(title || headerRight) && (
        <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && (
              <h2 className="text-[16px] font-bold text-[#343a40] dark:text-slate-100">{title}</h2>
            )}
            {subtitle && (
              <p className="mt-0.5 text-xs text-[#8e94a9] dark:text-slate-400">{subtitle}</p>
            )}
          </div>
          {headerRight}
        </div>
      )}
      <div className={contentClassName}>{children}</div>
    </div>
  )
}

export interface DonutSegment {
  label: string
  value: number
  color: string
  dotClass: string
}

export function PurpleDonutChart({ segments }: { segments: DonutSegment[] }) {
  const total = segments.reduce((acc, s) => acc + Math.max(0, s.value), 0)
  const radius = 56
  const circumference = 2 * Math.PI * radius
  let cumulativePct = 0

  return (
    <div className="flex flex-col items-center">
      <div className="relative my-2 flex items-center justify-center">
        <svg width="176" height="176" viewBox="0 0 160 160" className="-rotate-90">
          <circle
            cx="80"
            cy="80"
            r={radius}
            fill="transparent"
            stroke="currentColor"
            strokeWidth="26"
            className="text-[#f2edf3] dark:text-slate-800"
          />
          {total > 0 &&
            segments.map((seg) => {
              const pct = seg.value / total
              const dash = pct * circumference
              const offset = -cumulativePct * circumference
              cumulativePct += pct
              if (pct <= 0) return null
              return (
                <circle
                  key={seg.label}
                  cx="80"
                  cy="80"
                  r={radius}
                  fill="transparent"
                  stroke={seg.color}
                  strokeWidth="26"
                  strokeDasharray={`${dash} ${circumference - dash}`}
                  strokeDashoffset={offset}
                />
              )
            })}
        </svg>
      </div>

      <div className="mt-5 w-full space-y-3">
        {segments.map((seg) => {
          const pct = total > 0 ? Math.round((seg.value / total) * 100) : 0
          return (
            <div key={seg.label} className="flex items-center justify-between text-[13px]">
              <div className="flex items-center gap-2.5 text-[#495057] dark:text-slate-300">
                <span className={cn('size-3.5 rounded-full', seg.dotClass)} />
                <span>{seg.label}</span>
              </div>
              <span className="font-semibold text-[#343a40] dark:text-slate-200">{pct}%</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
