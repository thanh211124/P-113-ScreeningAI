import { useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Link, useNavigate } from 'react-router'
import { ArrowLeft, ScanSearch } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import PageHeader from '@/components/page-header'
import JDCriteriaView from '@/features/campaigns/components/jd-criteria-view'
import JDSourceInput from '@/features/campaigns/components/jd-source-input'
import ScoringModePicker from '@/features/campaigns/components/scoring-mode-picker'
import { getErrorMessage } from '@/api/api-error'
import { ROUTES } from '@/constants/routes'
import { useCreateCampaign, usePreviewJD } from '@/hooks/use-campaigns'
import { createCampaignSchema, type CreateCampaignFormInput } from '@/lib/validation'
import type { JDSource } from '@/types/api'

const JD_REQUIRED = 'Vui lòng tải file JD hoặc dán nội dung JD'

export default function CampaignCreatePage() {
  const navigate = useNavigate()
  const [jdSource, setJdSource] = useState<JDSource | null>(null)
  const [jdError, setJdError] = useState<string | undefined>()
  const preview = usePreviewJD()
  const create = useCreateCampaign()

  const form = useForm<CreateCampaignFormInput>({
    resolver: zodResolver(createCampaignSchema),
    defaultValues: { name: '', description: '', department: '', startDate: '', endDate: '' },
  })
  const { errors } = form.formState
  const busy = create.isPending

  function handleJDChange(source: JDSource | null) {
    setJdSource(source)
    setJdError(undefined)
    // Kết quả preview cũ không còn khớp với JD mới.
    preview.reset()
  }

  function handlePreview() {
    if (!jdSource) {
      setJdError(JD_REQUIRED)
      return
    }
    preview.mutate(jdSource, {
      onError: (err) => toast.error(getErrorMessage(err)),
    })
  }

  const onSubmit = form.handleSubmit((values) => {
    if (!jdSource) {
      setJdError(JD_REQUIRED)
      return
    }
    create.mutate(
      { ...values, jd: jdSource },
      {
        onSuccess: (campaign) => {
          toast.success(`Đã tạo đợt tuyển dụng ${campaign.code}`)
          void navigate(ROUTES.campaignDetail(campaign.id))
        },
        onError: (err) => toast.error(getErrorMessage(err)),
      },
    )
  }, () => {
    if (!jdSource) setJdError(JD_REQUIRED)
  })

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <Button variant="ghost" size="sm" asChild>
        <Link to={ROUTES.campaigns}>
          <ArrowLeft /> Danh sách đợt tuyển dụng
        </Link>
      </Button>
      <PageHeader
        title="Khởi tạo đợt tuyển dụng"
        description="Tải lên JD và chọn chế độ chấm điểm. Đợt mới ở trạng thái Nháp cho đến khi bạn mở tuyển."
      />

      <form onSubmit={onSubmit} className="space-y-6" noValidate>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">1. Thông tin đợt tuyển dụng</CardTitle>
          </CardHeader>
          <CardContent>
            <FieldGroup>
              <Field data-invalid={Boolean(errors.name)}>
                <FieldLabel htmlFor="name">Tên đợt tuyển dụng *</FieldLabel>
                <Input id="name" placeholder="VD: Tuyển Backend Q1/2027" disabled={busy} aria-invalid={Boolean(errors.name)} {...form.register('name')} />
                <FieldError errors={[errors.name]} />
              </Field>
              <Field data-invalid={Boolean(errors.description)}>
                <FieldLabel htmlFor="description">Mô tả</FieldLabel>
                <Textarea id="description" rows={3} disabled={busy} {...form.register('description')} />
                <FieldError errors={[errors.description]} />
              </Field>
              <div className="grid gap-5 md:grid-cols-2">
                <Field data-invalid={Boolean(errors.startDate)}>
                  <FieldLabel htmlFor="startDate">Ngày bắt đầu</FieldLabel>
                  <Input id="startDate" type="date" disabled={busy} {...form.register('startDate')} />
                  <FieldError errors={[errors.startDate]} />
                </Field>
                <Field data-invalid={Boolean(errors.endDate)}>
                  <FieldLabel htmlFor="endDate">Ngày kết thúc</FieldLabel>
                  <Input id="endDate" type="date" disabled={busy} aria-invalid={Boolean(errors.endDate)} {...form.register('endDate')} />
                  <FieldError errors={[errors.endDate]} />
                </Field>
              </div>
            </FieldGroup>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">2. Job Description</CardTitle>
            <CardDescription>
              Hệ thống tự bóc tách chức danh, kinh nghiệm, kỹ năng… Bấm "Đọc thử JD" để kiểm tra trước khi tạo.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <JDSourceInput onChange={handleJDChange} disabled={busy} error={jdError} />
            <div className="grid gap-5 md:grid-cols-2">
              <Field data-invalid={Boolean(errors.department)}>
                <FieldLabel htmlFor="department">Phòng ban (ghi đè)</FieldLabel>
                <Input
                  id="department"
                  placeholder={preview.data?.parsed.department ?? 'Để trống để lấy từ JD'}
                  disabled={busy}
                  {...form.register('department')}
                />
                <FieldError errors={[errors.department]} />
              </Field>
            </div>
            <Button type="button" variant="outline" onClick={handlePreview} disabled={busy || preview.isPending}>
              {preview.isPending ? <Spinner className="size-4" /> : <ScanSearch />} Đọc thử JD
            </Button>
            {preview.data && (
              <div className="rounded-lg border bg-muted/20 p-4">
                <p className="mb-4 text-xs text-muted-foreground">
                  Đã đọc {preview.data.textLength.toLocaleString('vi-VN')} ký tự
                  {preview.data.filename ? ` từ ${preview.data.filename}` : ''}. Bạn có thể chỉnh lại kỹ năng sau khi tạo đợt.
                </p>
                <JDCriteriaView criteria={preview.data.parsed} />
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">3. Chế độ chấm điểm *</CardTitle>
            <CardDescription>Quyết định trọng số khi AI chấm CV của đợt này.</CardDescription>
          </CardHeader>
          <CardContent>
            <Controller
              control={form.control}
              name="scoringMode"
              render={({ field, fieldState }) => (
                <Field data-invalid={Boolean(fieldState.error)}>
                  <ScoringModePicker value={field.value} onChange={field.onChange} disabled={busy} invalid={Boolean(fieldState.error)} />
                  <FieldError errors={[fieldState.error]} />
                </Field>
              )}
            />
          </CardContent>
        </Card>

        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" disabled={busy} asChild>
            <Link to={ROUTES.campaigns}>Huỷ</Link>
          </Button>
          <Button type="submit" disabled={busy}>
            {busy && <Spinner className="size-4" />} Tạo đợt tuyển dụng
          </Button>
        </div>
      </form>
    </div>
  )
}
