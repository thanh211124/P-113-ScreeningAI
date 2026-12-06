import type { ReactNode } from 'react'
import { Award, BookOpenCheck, Briefcase, Compass, GraduationCap, Sparkles, TriangleAlert, Wrench } from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import SkillBadges from '@/features/campaigns/components/skill-badges'
import { EMPLOYMENT_TYPE_LABELS, JOB_LEVEL_LABELS } from '@/features/campaigns/campaign-labels'
import { formatCertificate, formatGpa, formatYears, splitBenchmarkWarnings } from '@/features/campaigns/criteria-format'
import { formatRange } from '@/lib/format'
import type { ParsedJD } from '@/types/api'

interface JDCriteriaViewProps {
  criteria: ParsedJD
  /** Thay khu vực kỹ năng (vd: trình chỉnh sửa ở trang chi tiết). */
  skillsSlot?: ReactNode
}

/** Một ô thông tin: nhãn nhỏ phía trên, giá trị phía dưới. */
function Item({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="min-w-0 space-y-1.5">
      <dt className="flex items-center gap-1.5 text-xs text-muted-foreground [&_svg]:size-3.5">{label}</dt>
      <dd className="text-sm font-medium break-words">{children || '—'}</dd>
    </div>
  )
}

/** Khung nhóm tiêu chí — mọi nhóm dùng chung lưới 2 cột để các cột thẳng hàng. */
function Group({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <section className="space-y-4 rounded-lg border p-4">
      <h3 className="flex items-center gap-2 text-sm font-semibold [&_svg]:size-4 [&_svg]:text-muted-foreground">
        {icon}
        {title}
      </h3>
      {children}
    </section>
  )
}

function Grid({ children }: { children: ReactNode }) {
  return <dl className="grid gap-x-8 gap-y-4 md:grid-cols-2">{children}</dl>
}

/** Danh sách {name, isMandatory, evidence} → badge kèm câu căn cứ khi rê chuột. */
function NamedBadges({
  items,
  variant,
}: {
  items: { label: string; evidence: string | null }[]
  variant: 'default' | 'outline'
}) {
  return (
    <SkillBadges
      skills={items.map((x) => x.label)}
      variant={variant}
      evidence={Object.fromEntries(items.map((x) => [x.label, x.evidence ?? '']))}
    />
  )
}

export default function JDCriteriaView({ criteria: c, skillsSlot }: JDCriteriaViewProps) {
  const byAI = c.parser?.startsWith('llm') ?? false
  const { checks, suggestions } = splitBenchmarkWarnings(c.warnings)
  const certs = (mandatory: boolean) =>
    c.certificates
      .filter((x) => x.isMandatory === mandatory)
      .map((x) => ({ label: formatCertificate(x), evidence: x.evidence }))
  const domainItems = (mandatory: boolean) =>
    c.domainKnowledge.filter((x) => x.isMandatory === mandatory).map((x) => ({ label: x.name, evidence: x.evidence }))

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {byAI ? (
          <Badge variant="secondary">
            <Sparkles /> AI phân tích{c.aiModel ? ` · ${c.aiModel}` : ''}
          </Badge>
        ) : (
          <Badge variant="outline">Bóc tách theo quy tắc</Badge>
        )}
      </div>
      {c.summary && <p className="text-sm text-muted-foreground">{c.summary}</p>}

      {checks.length > 0 && (
        <Alert>
          <TriangleAlert className="size-4" />
          <AlertTitle>Cần kiểm tra lại</AlertTitle>
          <AlertDescription>
            <ul className="ml-4 list-disc">
              {checks.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      {suggestions.length > 0 && (
        <Alert>
          <BookOpenCheck className="size-4" />
          <AlertTitle>Gợi ý bổ sung (tham khảo thư viện JD chuẩn)</AlertTitle>
          <AlertDescription>
            <ul className="ml-4 list-disc">
              {suggestions.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      <dl className="grid grid-cols-2 gap-x-8 gap-y-4 md:grid-cols-4">
        <Item label="Chức danh">{c.title}</Item>
        <Item label="Cấp bậc">{c.level ? JOB_LEVEL_LABELS[c.level] : null}</Item>
        <Item label="Hình thức">{EMPLOYMENT_TYPE_LABELS[c.employmentType]}</Item>
        <Item label="Phòng ban">{c.department}</Item>
      </dl>

      <Group icon={<Wrench />} title="1. Kỹ năng">
        {skillsSlot ?? (
          <Grid>
            <Item label="Bắt buộc (must-have)">
              <SkillBadges skills={c.mandatorySkills} variant="default" evidence={c.skillEvidence} />
            </Item>
            <Item label="Ưu tiên (nice-to-have)">
              <SkillBadges skills={c.preferredSkills} variant="outline" evidence={c.skillEvidence} />
            </Item>
          </Grid>
        )}
      </Group>

      <Group icon={<Briefcase />} title="2. Kinh nghiệm & Dự án">
        <Grid>
          <Item label="Kinh nghiệm tối thiểu">{formatRange(c.experienceYearsMin, c.experienceYearsMax, formatYears)}</Item>
          <Item label="Lĩnh vực kinh nghiệm">{c.experienceField}</Item>
          {c.projectRequirements.length > 0 && (
            <div className="md:col-span-2">
              <Item label="Yêu cầu dự án">
                <ul className="ml-4 list-disc space-y-1 font-normal text-muted-foreground">
                  {c.projectRequirements.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </Item>
            </div>
          )}
        </Grid>
      </Group>

      <Group icon={<GraduationCap />} title="3. Học vấn & Chứng chỉ">
        <Grid>
          <Item label="Trình độ tối thiểu">{c.educationLevel}</Item>
          <Item label="GPA tối thiểu">{formatGpa(c.minGpa, c.gpaScale)}</Item>
          <div className="md:col-span-2">
            <Item label="Chuyên ngành">
              {c.majors.length > 0 ? <SkillBadges skills={c.majors} variant="outline" /> : null}
            </Item>
          </div>
          <Item
            label={
              <>
                <Award /> Chứng chỉ bắt buộc
              </>
            }
          >
            <NamedBadges items={certs(true)} variant="default" />
          </Item>
          <Item label="Chứng chỉ ưu tiên">
            <NamedBadges items={certs(false)} variant="outline" />
          </Item>
        </Grid>
      </Group>

      <Group icon={<Compass />} title="4. Lĩnh vực / Domain">
        <Grid>
          <div className="md:col-span-2">
            <Item label="Lĩnh vực">{c.domain}</Item>
          </div>
          <Item label="Nghiệp vụ bắt buộc">
            <NamedBadges items={domainItems(true)} variant="default" />
          </Item>
          <Item label="Nghiệp vụ ưu tiên">
            <NamedBadges items={domainItems(false)} variant="outline" />
          </Item>
        </Grid>
      </Group>
    </div>
  )
}
