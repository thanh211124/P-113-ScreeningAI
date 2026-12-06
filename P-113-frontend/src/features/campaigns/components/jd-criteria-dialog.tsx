import { useState, type ReactNode } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { SlidersHorizontal } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { EMPLOYMENT_TYPE_LABELS, JOB_LEVEL_LABELS } from '@/features/campaigns/campaign-labels'
import { certificatesToLines, parseCertificateLines } from '@/features/campaigns/criteria-format'
import { getErrorMessage } from '@/api/api-error'
import { useUpdateCampaign } from '@/hooks/use-campaigns'
import { jdCriteriaSchema, parseYears, type JDCriteriaInput } from '@/lib/validation'
import type { CampaignDetail, EmploymentType, JobLevel } from '@/types/api'

interface JDCriteriaDialogProps {
  campaign: CampaignDetail
  disabled?: boolean
}

const numText = (n: number | null | undefined) => (n === null || n === undefined ? '' : String(n))
const toLines = (text: string) => text.split('\n').map((l) => l.trim()).filter(Boolean)

function toFormValues(c: CampaignDetail): JDCriteriaInput {
  const j = c.job
  const domainLines = (mandatory: boolean) =>
    j.domainKnowledge
      .filter((d) => d.isMandatory === mandatory)
      .map((d) => d.name)
      .join('\n')
  return {
    title: j.title,
    department: j.department,
    level: j.level,
    employmentType: j.employmentType,
    summary: j.summary ?? '',
    experienceYearsMin: numText(j.experienceYearsMin),
    experienceYearsMax: numText(j.experienceYearsMax),
    experienceField: j.experienceField ?? '',
    projectRequirements: j.projectRequirements.join('\n'),
    educationLevel: j.educationLevel ?? '',
    majors: j.majors.join('\n'),
    minGpa: numText(j.minGpa),
    gpaScale: j.gpaScale === 10 ? '10' : j.gpaScale === 100 ? '100' : '4',
    mandatoryCertificates: certificatesToLines(j.certificates, true),
    preferredCertificates: certificatesToLines(j.certificates, false),
    acceptExpiredCertificates: j.certificates.filter((c) => c.acceptExpired).map((c) => c.name.toLowerCase()),
    domain: j.domain ?? '',
    mandatoryDomain: domainLines(true),
    preferredDomain: domainLines(false),
  }
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-4 rounded-lg border p-4">
      <h3 className="text-sm font-semibold">{title}</h3>
      <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2">{children}</div>
    </section>
  )
}

/** Recruiter rà soát và sửa tiêu chí chấm Vòng 1 do AI/parser bóc tách (HITL). Kỹ năng sửa ở SkillEditor. */
export default function JDCriteriaDialog({ campaign, disabled }: JDCriteriaDialogProps) {
  const [open, setOpen] = useState(false)
  const update = useUpdateCampaign(campaign.id)
  const form = useForm<JDCriteriaInput>({
    resolver: zodResolver(jdCriteriaSchema),
    defaultValues: toFormValues(campaign),
  })
  const { errors } = form.formState

  const onSubmit = form.handleSubmit((v) => {
    update.mutate(
      {
        jd: {
          title: v.title,
          department: v.department,
          level: v.level,
          employmentType: v.employmentType,
          summary: v.summary || null,
          experienceYearsMin: v.experienceYearsMin === '' ? 0 : parseYears(v.experienceYearsMin),
          experienceYearsMax: v.experienceYearsMax === '' ? null : parseYears(v.experienceYearsMax),
          experienceField: v.experienceField || null,
          projectRequirements: toLines(v.projectRequirements),
          educationLevel: v.educationLevel || null,
          majors: toLines(v.majors),
          minGpa: v.minGpa === '' ? null : parseYears(v.minGpa),
          gpaScale: v.minGpa === '' ? null : Number(v.gpaScale),
          certificates: [
            ...parseCertificateLines(v.mandatoryCertificates, true),
            ...parseCertificateLines(v.preferredCertificates, false),
          ].map((c) => ({ ...c, acceptExpired: v.acceptExpiredCertificates.includes(c.name.toLowerCase()) })),
          domain: v.domain || null,
          domainKnowledge: [
            ...toLines(v.mandatoryDomain).map((name) => ({ name, isMandatory: true })),
            ...toLines(v.preferredDomain).map((name) => ({ name, isMandatory: false })),
          ],
        },
      },
      {
        onSuccess: () => {
          toast.success('Đã lưu tiêu chí JD')
          setOpen(false)
        },
        onError: (err) => toast.error(getErrorMessage(err)),
      },
    )
  })

  const busy = update.isPending
  const [mandatoryCertText, preferredCertText] = useWatch({
    control: form.control,
    name: ['mandatoryCertificates', 'preferredCertificates'],
  })
  const certNames = [
    ...new Set(
      [...parseCertificateLines(mandatoryCertText, true), ...parseCertificateLines(preferredCertText, false)].map(
        (c) => c.name,
      ),
    ),
  ]

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (next) form.reset(toFormValues(campaign))
        setOpen(next)
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" disabled={disabled}>
          <SlidersHorizontal /> Chỉnh sửa tiêu chí
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
        <form onSubmit={onSubmit} noValidate className="space-y-5">
          <DialogHeader>
            <DialogTitle>Chỉnh sửa tiêu chí chấm Vòng 1</DialogTitle>
            <DialogDescription>
              Sửa lại kết quả AI bóc tách từ JD. Chức danh cũng là tên đợt tuyển dụng. Kỹ năng (nhóm 1) sửa bằng nút
              "Chỉnh kỹ năng" trên trang.
            </DialogDescription>
          </DialogHeader>

          <FieldGroup className="gap-4">
            <Section title="Thông tin vị trí">
              <Field data-invalid={Boolean(errors.title)}>
                <FieldLabel htmlFor="jd-title">Chức danh *</FieldLabel>
                <Input id="jd-title" aria-invalid={Boolean(errors.title)} disabled={busy} {...form.register('title')} />
                <FieldError errors={[errors.title]} />
              </Field>
              <Field data-invalid={Boolean(errors.department)}>
                <FieldLabel htmlFor="jd-department">Phòng ban *</FieldLabel>
                <Input
                  id="jd-department"
                  aria-invalid={Boolean(errors.department)}
                  disabled={busy}
                  {...form.register('department')}
                />
                <FieldError errors={[errors.department]} />
              </Field>
              <Field>
                <FieldLabel htmlFor="jd-level">Cấp bậc</FieldLabel>
                <Controller
                  control={form.control}
                  name="level"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={(v) => field.onChange(v as JobLevel)} disabled={busy}>
                      <SelectTrigger id="jd-level" className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {(Object.keys(JOB_LEVEL_LABELS) as JobLevel[]).map((k) => (
                          <SelectItem key={k} value={k}>
                            {JOB_LEVEL_LABELS[k]}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  )}
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="jd-employment">Hình thức</FieldLabel>
                <Controller
                  control={form.control}
                  name="employmentType"
                  render={({ field }) => (
                    <Select
                      value={field.value}
                      onValueChange={(v) => field.onChange(v as EmploymentType)}
                      disabled={busy}
                    >
                      <SelectTrigger id="jd-employment" className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {(Object.keys(EMPLOYMENT_TYPE_LABELS) as EmploymentType[]).map((k) => (
                          <SelectItem key={k} value={k}>
                            {EMPLOYMENT_TYPE_LABELS[k]}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  )}
                />
              </Field>
              <Field data-invalid={Boolean(errors.summary)} className="sm:col-span-2">
                <FieldLabel htmlFor="jd-summary">Tóm tắt vị trí</FieldLabel>
                <Textarea id="jd-summary" rows={2} disabled={busy} {...form.register('summary')} />
                <FieldError errors={[errors.summary]} />
              </Field>
            </Section>

            <Section title="2. Kinh nghiệm & Dự án">
              <Field data-invalid={Boolean(errors.experienceYearsMin)}>
                <FieldLabel htmlFor="jd-exp-min">Kinh nghiệm tối thiểu (năm)</FieldLabel>
                <Input id="jd-exp-min" inputMode="decimal" placeholder="0" disabled={busy} {...form.register('experienceYearsMin')} />
                <FieldDescription>0.5 = 6 tháng.</FieldDescription>
                <FieldError errors={[errors.experienceYearsMin]} />
              </Field>
              <Field data-invalid={Boolean(errors.experienceYearsMax)}>
                <FieldLabel htmlFor="jd-exp-max">Kinh nghiệm tối đa (năm)</FieldLabel>
                <Input
                  id="jd-exp-max"
                  inputMode="decimal"
                  placeholder="Để trống = không giới hạn"
                  disabled={busy}
                  {...form.register('experienceYearsMax')}
                />
                <FieldError errors={[errors.experienceYearsMax]} />
              </Field>
              <Field data-invalid={Boolean(errors.experienceField)}>
                <FieldLabel htmlFor="jd-exp-field">Lĩnh vực kinh nghiệm</FieldLabel>
                <Input id="jd-exp-field" placeholder="VD: Backend" disabled={busy} {...form.register('experienceField')} />
                <FieldError errors={[errors.experienceField]} />
              </Field>
              <Field>
                <FieldLabel htmlFor="jd-projects">Yêu cầu dự án</FieldLabel>
                <Textarea id="jd-projects" rows={2} disabled={busy} {...form.register('projectRequirements')} />
                <FieldDescription>Mỗi dòng là 1 yêu cầu.</FieldDescription>
              </Field>
            </Section>

            <Section title="3. Học vấn & Chứng chỉ">
              <Field data-invalid={Boolean(errors.educationLevel)}>
                <FieldLabel htmlFor="jd-education">Trình độ tối thiểu</FieldLabel>
                <Input id="jd-education" placeholder="VD: Đại học" disabled={busy} {...form.register('educationLevel')} />
                <FieldError errors={[errors.educationLevel]} />
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field data-invalid={Boolean(errors.minGpa)}>
                  <FieldLabel htmlFor="jd-gpa">GPA tối thiểu</FieldLabel>
                  <Input id="jd-gpa" inputMode="decimal" placeholder="VD: 3.0" disabled={busy} {...form.register('minGpa')} />
                  <FieldError errors={[errors.minGpa]} />
                </Field>
                <Field>
                  <FieldLabel htmlFor="jd-gpa-scale">Thang điểm</FieldLabel>
                  <Controller
                    control={form.control}
                    name="gpaScale"
                    render={({ field }) => (
                      <Select value={field.value} onValueChange={field.onChange} disabled={busy}>
                        <SelectTrigger id="jd-gpa-scale" className="w-full">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="4">Thang 4</SelectItem>
                          <SelectItem value="10">Thang 10</SelectItem>
                          <SelectItem value="100">Thang 100</SelectItem>
                        </SelectContent>
                      </Select>
                    )}
                  />
                </Field>
              </div>
              <Field className="sm:col-span-2">
                <FieldLabel htmlFor="jd-majors">Chuyên ngành</FieldLabel>
                <Textarea id="jd-majors" rows={2} disabled={busy} {...form.register('majors')} />
                <FieldDescription>Mỗi dòng 1 ngành. Để trống = không giới hạn ngành.</FieldDescription>
              </Field>
              <Field>
                <FieldLabel htmlFor="jd-certs-required">Chứng chỉ bắt buộc</FieldLabel>
                <Textarea id="jd-certs-required" rows={3} disabled={busy} {...form.register('mandatoryCertificates')} />
                <FieldDescription>Mỗi dòng 1 chứng chỉ, số cuối dòng là điểm tối thiểu. VD: IELTS 6.5</FieldDescription>
              </Field>
              <Field>
                <FieldLabel htmlFor="jd-certs-preferred">Chứng chỉ ưu tiên</FieldLabel>
                <Textarea id="jd-certs-preferred" rows={3} disabled={busy} {...form.register('preferredCertificates')} />
                <FieldDescription>VD: AWS Solutions Architect, JLPT N2</FieldDescription>
              </Field>
              {certNames.length > 0 && (
                <Field className="sm:col-span-2">
                  <FieldLabel>Chấp nhận chứng chỉ đã hết hạn</FieldLabel>
                  <Controller
                    control={form.control}
                    name="acceptExpiredCertificates"
                    render={({ field }) => (
                      <div className="flex flex-wrap gap-x-5 gap-y-2">
                        {certNames.map((name) => {
                          const key = name.toLowerCase()
                          return (
                            <label key={key} className="flex items-center gap-2 text-sm">
                              <Checkbox
                                checked={field.value.includes(key)}
                                disabled={busy}
                                onCheckedChange={(checked) =>
                                  field.onChange(
                                    checked ? [...field.value, key] : field.value.filter((v) => v !== key),
                                  )
                                }
                              />
                              {name}
                            </label>
                          )
                        })}
                      </div>
                    )}
                  />
                  <FieldDescription>
                    Mặc định chứng chỉ quá hạn (IELTS/TOEIC quá 2 năm, AWS quá 3 năm…) bị đánh dấu "Cần kiểm tra". Tick để
                    vẫn tính là đạt.
                  </FieldDescription>
                </Field>
              )}
            </Section>

            <Section title="4. Lĩnh vực / Domain">
              <Field data-invalid={Boolean(errors.domain)} className="sm:col-span-2">
                <FieldLabel htmlFor="jd-domain">Lĩnh vực</FieldLabel>
                <Input id="jd-domain" placeholder="VD: Fintech - Thanh toán, Game mobile" disabled={busy} {...form.register('domain')} />
                <FieldError errors={[errors.domain]} />
              </Field>
              <Field>
                <FieldLabel htmlFor="jd-domain-required">Nghiệp vụ bắt buộc</FieldLabel>
                <Textarea id="jd-domain-required" rows={3} disabled={busy} {...form.register('mandatoryDomain')} />
                <FieldDescription>Mỗi dòng 1 nghiệp vụ. VD: Nghiệp vụ thanh toán điện tử</FieldDescription>
              </Field>
              <Field>
                <FieldLabel htmlFor="jd-domain-preferred">Nghiệp vụ ưu tiên</FieldLabel>
                <Textarea id="jd-domain-preferred" rows={3} disabled={busy} {...form.register('preferredDomain')} />
                <FieldDescription>VD: Phát triển game mobile</FieldDescription>
              </Field>
            </Section>
          </FieldGroup>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)} disabled={busy}>
              Huỷ
            </Button>
            <Button type="submit" disabled={busy}>
              {busy && <Spinner className="size-4" />} Lưu tiêu chí
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
