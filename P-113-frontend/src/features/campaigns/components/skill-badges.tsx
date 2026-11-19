import { Badge } from '@/components/ui/badge'

interface SkillBadgesProps {
  skills: string[]
  variant: 'default' | 'outline'
}

export default function SkillBadges({ skills, variant }: SkillBadgesProps) {
  if (skills.length === 0) return <span className="text-sm text-muted-foreground">Chưa có</span>
  return (
    <div className="flex flex-wrap gap-1.5">
      {skills.map((s) => (
        <Badge key={s} variant={variant}>
          {s}
        </Badge>
      ))}
    </div>
  )
}
