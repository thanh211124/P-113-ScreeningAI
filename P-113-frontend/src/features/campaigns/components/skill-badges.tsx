import { Badge } from '@/components/ui/badge'

interface SkillBadgesProps {
  skills: string[]
  variant: 'default' | 'outline'
  /** Căn cứ AI trích từ JD — hiện khi rê chuột lên kỹ năng. */
  evidence?: Record<string, string>
}

export default function SkillBadges({ skills, variant, evidence }: SkillBadgesProps) {
  if (skills.length === 0) return <span className="text-sm text-muted-foreground">Chưa có</span>
  return (
    <div className="flex flex-wrap gap-1.5">
      {skills.map((s) => (
        <Badge key={s} variant={variant} title={evidence?.[s] ? `Căn cứ trong JD: “${evidence[s]}”` : undefined}>
          {s}
        </Badge>
      ))}
    </div>
  )
}
