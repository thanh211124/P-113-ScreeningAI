import { useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { SlidersHorizontal } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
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
import { getErrorMessage } from '@/api/api-error'
import { useUpdateCampaign } from '@/hooks/use-campaigns'
import { jdCriteriaSchema, parseMoney, parseYears, type JDCriteriaInput } from '@/lib/validation'
import type { CampaignDetail, EmploymentType, JobLevel } from '@/types/api'

interface JDCriteriaDialogProps {
  campaign: CampaignDetail
  disabled?: boolean
}

const numText = (n: number | null | undefined) => (n === null || n === undefined ? '' : String(n))
const toLines = (text: string) => text.split('\n').map((l) => l.trim()).filter(Boolean)

function toFormValues(c: CampaignDetail): JDCriteriaInput {
  const j = c.job
  return {
    title: j.title,
    department: j.department,
    level: j.level,
    employmentType: j.employmentType,
    location: j.location ?? '',
    educationLevel: j.educationLevel ?? '',
    experienceYearsMin: numText(j.experienceYearsMin),
    experienceYearsMax: numText(j.experienceYearsMax),
    minSalary: numText(j.minSalary),
    maxSalary: numText(j.maxSalary),
    currency: j.currency,
    requirements: j.requirements.join('\n'),
    responsibilities: j.responsibilities.join('\n'),
    niceToHave: j.niceToHave.join('\n'),
    benefits: j.benefits.join('\n'),
  }
}

const SECTIONS: { name: 'requirements' | 'responsibilities' | 'niceToHave' | 'benefits'; label: string }[] = [
  { name: 'requirements', label: 'Yêu cầu' },
  { name: 'responsibilities', label: 'Mô tả công việc' },
  { name: 'niceToHave', label: 'Ưu tiên' },
  { name: 'benefits', label: 'Quyền lợi' },
]

/** Recruiter rà soát và sửa toàn bộ tiêu chí do parser bóc tách (HITL). Kỹ năng sửa ở SkillEditor. */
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
          location: v.location || null,
          educationLevel: v.educationLevel || null,
          experienceYearsMin: v.experienceYearsMin === '' ? 0 : parseYears(v.experienceYearsMin),
          experienceYearsMax: v.experienceYearsMax === '' ? null : parseYears(v.experienceYearsMax),
          minSalary: v.minSalary === '' ? null : parseMoney(v.minSalary),
          maxSalary: v.maxSalary === '' ? null : parseMoney(v.maxSalary),
          currency: v.currency.toUpperCase(),
          requirements: toLines(v.requirements),
          responsibilities: toLines(v.responsibilities),
          niceToHave: toLines(v.niceToHave),
          benefits: toLines(v.benefits),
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
            <DialogTitle>Chỉnh sửa tiêu chí đã bóc tách</DialogTitle>
            <DialogDescription>
              Sửa lại kết quả hệ thống tự đọc từ JD. Chức danh cũng là tên đợt tuyển dụng.
            </DialogDescription>
          </DialogHeader>

          <FieldGroup>
            <div className="grid gap-4 sm:grid-cols-2">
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

              <Field data-invalid={Boolean(errors.location)}>
                <FieldLabel htmlFor="jd-location">Địa điểm</FieldLabel>
                <Input id="jd-location" disabled={busy} {...form.register('location')} />
                <FieldError errors={[errors.location]} />
              </Field>
              <Field data-invalid={Boolean(errors.educationLevel)}>
                <FieldLabel htmlFor="jd-education">Học vấn</FieldLabel>
                <Input id="jd-education" placeholder="VD: Đại học" disabled={busy} {...form.register('educationLevel')} />
                <FieldError errors={[errors.educationLevel]} />
              </Field>

              <Field data-invalid={Boolean(errors.experienceYearsMin)}>
                <FieldLabel htmlFor="jd-exp-min">Kinh nghiệm tối thiểu (năm)</FieldLabel>
                <Input id="jd-exp-min" inputMode="decimal" placeholder="0" disabled={busy} {...form.register('experienceYearsMin')} />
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
            </div>

            <div className="grid gap-4 sm:grid-cols-[1fr_1fr_8rem]">
              <Field data-invalid={Boolean(errors.minSalary)}>
                <FieldLabel htmlFor="jd-salary-min">Lương tối thiểu</FieldLabel>
                <Input id="jd-salary-min" inputMode="numeric" placeholder="VD: 15000000" disabled={busy} {...form.register('minSalary')} />
                <FieldError errors={[errors.minSalary]} />
              </Field>
              <Field data-invalid={Boolean(errors.maxSalary)}>
                <FieldLabel htmlFor="jd-salary-max">Lương tối đa</FieldLabel>
                <Input id="jd-salary-max" inputMode="numeric" placeholder="VD: 25000000" disabled={busy} {...form.register('maxSalary')} />
                <FieldError errors={[errors.maxSalary]} />
              </Field>
              <Field data-invalid={Boolean(errors.currency)}>
                <FieldLabel htmlFor="jd-currency">Tiền tệ</FieldLabel>
                <Input id="jd-currency" disabled={busy} {...form.register('currency')} />
                <FieldError errors={[errors.currency]} />
              </Field>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              {SECTIONS.map((s) => (
                <Field key={s.name}>
                  <FieldLabel htmlFor={`jd-${s.name}`}>{s.label}</FieldLabel>
                  <Textarea id={`jd-${s.name}`} rows={5} disabled={busy} {...form.register(s.name)} />
                  <FieldDescription>Mỗi dòng là 1 mục.</FieldDescription>
                </Field>
              ))}
            </div>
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
