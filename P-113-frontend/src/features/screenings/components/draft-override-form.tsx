import { useEffect } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm, useWatch } from 'react-hook-form'
import { AlertCircle, CheckCircle2, Clock, SlidersHorizontal, Undo2, XCircle } from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { getErrorMessage } from '@/api/api-error'
import { useSubmitDraftOverride, useWithdrawDraftOverride } from '@/hooks/use-screenings'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import { draftOverrideSchema, type DraftOverrideFormInput } from '@/lib/validation'
import type { ScreeningDetail } from '@/types/api'

interface DraftOverrideFormProps {
  campaignId: string
  detail: ScreeningDetail
  disabled?: boolean
}

function computeWeightedScore(
  scores: { skillScore: number; experienceScore: number; educationScore: number; domainScore: number },
  weights: Record<string, number>,
): number {
  const ws = Number(weights.skill_weight ?? 0.4)
  const we = Number(weights.experience_weight ?? 0.3)
  const wed = Number(weights.education_weight ?? 0.15)
  const wd = Number(weights.domain_weight ?? 0.15)
  const sum = ws + we + wed + wd || 1
  const val =
    (ws * (Number(scores.skillScore) || 0) +
      we * (Number(scores.experienceScore) || 0) +
      wed * (Number(scores.educationScore) || 0) +
      wd * (Number(scores.domainScore) || 0)) /
    sum
  return Math.round(Math.max(0, Math.min(100, val)) * 100) / 100
}

export default function DraftOverrideForm({ campaignId, detail, disabled = false }: DraftOverrideFormProps) {
  const mutation = useSubmitDraftOverride(campaignId)
  const withdrawMutation = useWithdrawDraftOverride(campaignId)
  const existing = detail.draftOverride

  const {
    register,
    handleSubmit,
    control,
    reset,
    formState: { errors },
  } = useForm<DraftOverrideFormInput>({
    resolver: zodResolver(draftOverrideSchema),
    defaultValues: {
      skillScore: existing?.status === 'pending' ? existing.proposedScores.skillScore : detail.skillScore,
      experienceScore:
        existing?.status === 'pending' ? existing.proposedScores.experienceScore : detail.experienceScore,
      educationScore: existing?.status === 'pending' ? existing.proposedScores.educationScore : detail.educationScore,
      domainScore: existing?.status === 'pending' ? existing.proposedScores.domainScore : detail.domainScore,
      reason: existing?.status === 'pending' ? existing.reason : '',
    },
  })

  useEffect(() => {
    reset({
      skillScore: existing?.status === 'pending' ? existing.proposedScores.skillScore : detail.skillScore,
      experienceScore:
        existing?.status === 'pending' ? existing.proposedScores.experienceScore : detail.experienceScore,
      educationScore: existing?.status === 'pending' ? existing.proposedScores.educationScore : detail.educationScore,
      domainScore: existing?.status === 'pending' ? existing.proposedScores.domainScore : detail.domainScore,
      reason: existing?.status === 'pending' ? existing.reason : '',
    })
  }, [detail.id, detail.skillScore, detail.experienceScore, detail.educationScore, detail.domainScore, existing, reset])

  const watched = useWatch({ control })
  const previewOverall = computeWeightedScore(
    {
      skillScore: Number(watched.skillScore ?? detail.skillScore),
      experienceScore: Number(watched.experienceScore ?? detail.experienceScore),
      educationScore: Number(watched.educationScore ?? detail.educationScore),
      domainScore: Number(watched.domainScore ?? detail.domainScore),
    },
    detail.scoreBreakdown.weightsUsed,
  )
  const delta = Math.round((previewOverall - detail.overallScore) * 10) / 10
  const isFinalized = detail.hitlStatus === 'final_shortlisted' || detail.hitlStatus === 'final_rejected'

  function onSubmit(values: DraftOverrideFormInput) {
    mutation.mutate(
      { screeningId: detail.id, input: values },
      {
        onSuccess: () => {
          toast.success(`Đã gửi đề xuất sửa điểm cho ${detail.maskedCode} trình HR Manager duyệt.`)
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể gửi đề xuất sửa điểm.')),
      },
    )
  }

  return (
    <div className="space-y-4 rounded-lg border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-sm font-semibold">
          <SlidersHorizontal className="size-4 text-primary" /> Đề xuất sửa điểm (Draft Override · UC-07)
        </h3>
        {existing && (
          <Badge
            variant="outline"
            className={cn(
              'text-[11px]',
              existing.status === 'pending' &&
                'border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-900 dark:bg-violet-950/50 dark:text-violet-300',
              existing.status === 'approved' &&
                'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300',
              existing.status === 'rejected' &&
                'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-300',
            )}
          >
            {existing.status === 'pending' && <Clock className="mr-1 size-3" />}
            {existing.status === 'approved' && <CheckCircle2 className="mr-1 size-3" />}
            {existing.status === 'rejected' && <XCircle className="mr-1 size-3" />}
            {existing.status === 'pending'
              ? 'Đang chờ HR Manager duyệt'
              : existing.status === 'approved'
                ? 'Đã được HR Manager duyệt'
                : 'Đã bị HR Manager bác bỏ'}
          </Badge>
        )}
      </div>

      {existing?.status === 'rejected' && existing.decisionNotes && (
        <Alert variant="destructive">
          <AlertCircle className="size-4" />
          <AlertTitle className="text-xs">Đề xuất trước đã bị bác bỏ bởi {existing.decidedByName}</AlertTitle>
          <AlertDescription className="text-xs">{existing.decisionNotes}</AlertDescription>
        </Alert>
      )}

      {existing?.status === 'pending' && (
        <Alert className="border-violet-200 bg-violet-50/60 dark:border-violet-900 dark:bg-violet-950/30">
          <Clock className="size-4 text-violet-600" />
          <AlertTitle className="text-xs text-violet-800 dark:text-violet-300">
            Đề xuất đang chờ duyệt · gửi bởi {existing.requestedByName}
            {existing.requestedAt ? ` (${formatDateTime(existing.requestedAt)})` : ''}
          </AlertTitle>
          <AlertDescription className="text-xs text-violet-700 dark:text-violet-300">
            Điểm AI gốc: <strong>{existing.originalScores.overallScore.toFixed(1)}</strong> → Đề xuất:{' '}
            <strong>{existing.proposedScores.overallScore.toFixed(1)}</strong>. Bạn có thể cập nhật lại đề xuất bên
            dưới nếu cần bổ sung căn cứ.
          </AlertDescription>
        </Alert>
      )}

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-3">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="space-y-1">
            <Label htmlFor="ov-skill" className="text-xs">
              Kỹ năng (AI: {detail.skillScore.toFixed(0)})
            </Label>
            <Input
              id="ov-skill"
              type="number"
              step="0.5"
              min={0}
              max={100}
              disabled={disabled || isFinalized || mutation.isPending}
              {...register('skillScore')}
            />
            {errors.skillScore && <p className="text-[11px] text-destructive">{errors.skillScore.message}</p>}
          </div>
          <div className="space-y-1">
            <Label htmlFor="ov-exp" className="text-xs">
              Kinh nghiệm (AI: {detail.experienceScore.toFixed(0)})
            </Label>
            <Input
              id="ov-exp"
              type="number"
              step="0.5"
              min={0}
              max={100}
              disabled={disabled || isFinalized || mutation.isPending}
              {...register('experienceScore')}
            />
            {errors.experienceScore && <p className="text-[11px] text-destructive">{errors.experienceScore.message}</p>}
          </div>
          <div className="space-y-1">
            <Label htmlFor="ov-edu" className="text-xs">
              Học vấn (AI: {detail.educationScore.toFixed(0)})
            </Label>
            <Input
              id="ov-edu"
              type="number"
              step="0.5"
              min={0}
              max={100}
              disabled={disabled || isFinalized || mutation.isPending}
              {...register('educationScore')}
            />
            {errors.educationScore && <p className="text-[11px] text-destructive">{errors.educationScore.message}</p>}
          </div>
          <div className="space-y-1">
            <Label htmlFor="ov-domain" className="text-xs">
              Lĩnh vực (AI: {detail.domainScore.toFixed(0)})
            </Label>
            <Input
              id="ov-domain"
              type="number"
              step="0.5"
              min={0}
              max={100}
              disabled={disabled || isFinalized || mutation.isPending}
              {...register('domainScore')}
            />
            {errors.domainScore && <p className="text-[11px] text-destructive">{errors.domainScore.message}</p>}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border bg-muted/30 px-3 py-2 text-xs">
          <span className="text-muted-foreground">Điểm tổng dự kiến theo trọng số chiến dịch:</span>
          <div className="flex items-center gap-2 font-mono font-semibold">
            <span>{detail.overallScore.toFixed(1)}</span>
            <span className="text-muted-foreground">→</span>
            <span className="text-sm text-foreground">{previewOverall.toFixed(1)}</span>
            <Badge
              variant="outline"
              className={cn(
                'text-[11px]',
                delta > 0 && 'border-emerald-200 bg-emerald-50 text-emerald-700',
                delta < 0 && 'border-rose-200 bg-rose-50 text-rose-700',
              )}
            >
              {delta >= 0 ? `+${delta.toFixed(1)}` : delta.toFixed(1)}
            </Badge>
          </div>
        </div>

        <div className="space-y-1">
          <Label htmlFor="ov-reason" className="text-xs">
            Lý do giải trình sửa điểm <span className="text-destructive">*</span>
          </Label>
          <Textarea
            id="ov-reason"
            rows={3}
            placeholder="Trích dẫn cụ thể chi tiết trên CV gốc mà AI chấm chưa sát để HR Manager thẩm định (tối thiểu 10 ký tự)..."
            disabled={disabled || isFinalized || mutation.isPending}
            {...register('reason')}
          />
          {errors.reason && <p className="text-xs text-destructive">{errors.reason.message}</p>}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] text-muted-foreground">
            {isFinalized
              ? 'Hồ sơ đã chốt cuối — cần HR Manager trả lại trước khi đề xuất sửa điểm.'
              : 'Điểm chính thức chỉ thay đổi sau khi HR Manager phê duyệt.'}
          </span>
          <div className="flex items-center gap-2">
            {existing?.status === 'pending' && !isFinalized && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={disabled || withdrawMutation.isPending || mutation.isPending}
                onClick={() => {
                  withdrawMutation.mutate(detail.id, {
                    onSuccess: () => toast.success(`Đã rút lại đề xuất sửa điểm cho ${detail.maskedCode}.`),
                    onError: (err) => toast.error(getErrorMessage(err, 'Không thể rút lại đề xuất sửa điểm.')),
                  })
                }}
              >
                {withdrawMutation.isPending ? (
                  <Spinner className="mr-1.5 size-3.5" />
                ) : (
                  <Undo2 className="mr-1.5 size-3.5" />
                )}
                Rút lại đề xuất
              </Button>
            )}
            <Button type="submit" size="sm" disabled={disabled || isFinalized || mutation.isPending}>
              {mutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
              {existing?.status === 'pending' ? 'Cập nhật đề xuất sửa điểm' : 'Gửi yêu cầu sửa điểm'}
            </Button>
          </div>
        </div>
      </form>
    </div>
  )
}
