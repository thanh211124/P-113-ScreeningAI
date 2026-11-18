import type { ReactNode } from 'react'
import { TriangleAlert } from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import SkillBadges from '@/features/campaigns/components/skill-badges'
import { EMPLOYMENT_TYPE_LABELS, JOB_LEVEL_LABELS } from '@/features/campaigns/campaign-labels'
import { formatMoney, formatRange } from '@/lib/format'
import type { ParsedJD } from '@/types/api'

interface JDCriteriaViewProps {
  criteria: ParsedJD
  /** Thay khu vực kỹ năng (vd: trình chỉnh sửa ở trang chi tiết). */
  skillsSlot?: ReactNode
}

function Item({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium break-words">{value || '—'}</dd>
    </div>
  )
}

function SectionList({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null
  return (
    <div className="space-y-1.5">
      <h4 className="text-sm font-semibold">{title}</h4>
      <ul className="ml-4 list-disc space-y-1 text-sm text-muted-foreground">
        {items.map((line, i) => (
          <li key={i}>{line}</li>
        ))}
      </ul>
    </div>
  )
}

export default function JDCriteriaView({ criteria: c, skillsSlot }: JDCriteriaViewProps) {
  const years = (n: number) => `${n} năm`
  return (
    <div className="space-y-5">
      {c.warnings.length > 0 && (
        <Alert>
          <TriangleAlert className="size-4" />
          <AlertTitle>Cần kiểm tra lại</AlertTitle>
          <AlertDescription>
            <ul className="ml-4 list-disc">
              {c.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      <dl className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Item label="Chức danh" value={c.title} />
        <Item label="Cấp bậc" value={c.level ? JOB_LEVEL_LABELS[c.level] : null} />
        <Item label="Hình thức" value={EMPLOYMENT_TYPE_LABELS[c.employmentType]} />
        <Item label="Địa điểm" value={c.location} />
        <Item label="Kinh nghiệm" value={formatRange(c.experienceYearsMin, c.experienceYearsMax, years)} />
        <Item label="Học vấn" value={c.educationLevel} />
        <Item
          label="Mức lương"
          value={formatRange(c.minSalary, c.maxSalary, (n) => formatMoney(n, c.currency))}
        />
        <Item label="Phòng ban" value={c.department} />
      </dl>

      {skillsSlot ?? (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-1.5">
            <h4 className="text-sm font-semibold">Kỹ năng bắt buộc</h4>
            <SkillBadges skills={c.mandatorySkills} variant="default" />
          </div>
          <div className="space-y-1.5">
            <h4 className="text-sm font-semibold">Kỹ năng ưu tiên</h4>
            <SkillBadges skills={c.preferredSkills} variant="outline" />
          </div>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <SectionList title="Yêu cầu" items={c.requirements} />
        <SectionList title="Mô tả công việc" items={c.responsibilities} />
        <SectionList title="Ưu tiên" items={c.niceToHave} />
        <SectionList title="Quyền lợi" items={c.benefits} />
      </div>
    </div>
  )
}
