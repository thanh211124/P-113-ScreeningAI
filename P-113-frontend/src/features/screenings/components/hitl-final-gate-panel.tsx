import { useEffect, useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import {
  AlertTriangle,
  CheckCircle2,
  Lock,
  RotateCcw,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  Unlock,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import HitlStatusBadge from '@/features/screenings/components/hitl-status-badge'
import { getErrorMessage } from '@/api/api-error'
import { useDecideDraftOverride, useSubmitFinalDecision } from '@/hooks/use-screenings'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import {
  finalDecisionSchema,
  overrideDecisionSchema,
  type FinalDecisionFormInput,
  type OverrideDecisionFormInput,
} from '@/lib/validation'
import type { FinalGateDecision, OverrideDecision, ScreeningDetail } from '@/types/api'

interface HitlFinalGatePanelProps {
  campaignId: string
  detail: ScreeningDetail
  canCheck: boolean
  disabled?: boolean
  onFinalized?: (decision: FinalGateDecision) => void
}

export default function HitlFinalGatePanel({
  campaignId,
  detail,
  canCheck,
  disabled = false,
  onFinalized,
}: HitlFinalGatePanelProps) {
  const overrideMutation = useDecideDraftOverride(campaignId)
  const finalMutation = useSubmitFinalDecision(campaignId)
  const [selectedGate, setSelectedGate] = useState<FinalGateDecision>('FINAL_SHORTLISTED')
  const [confirmGate, setConfirmGate] = useState<{ decision: FinalGateDecision; reason: string } | null>(null)

  const overrideForm = useForm<OverrideDecisionFormInput>({
    resolver: zodResolver(overrideDecisionSchema),
    defaultValues: { decision: 'approve', notes: '' },
  })

  const finalForm = useForm<FinalDecisionFormInput>({
    resolver: zodResolver(finalDecisionSchema),
    defaultValues: { decision: 'FINAL_SHORTLISTED', reason: '' },
  })

  useEffect(() => {
    overrideForm.reset({ decision: 'approve', notes: '' })
    finalForm.reset({ decision: 'FINAL_SHORTLISTED', reason: '' })
  }, [detail.id, overrideForm, finalForm])

  const pendingOverride = detail.draftOverride?.status === 'pending' ? detail.draftOverride : null

  function submitOverride(decision: OverrideDecision) {
    overrideForm.setValue('decision', decision)
    void overrideForm.handleSubmit((values) => {
      overrideMutation.mutate(
        { screeningId: detail.id, input: { decision, notes: values.notes || undefined } },
        {
          onSuccess: () => {
            toast.success(
              decision === 'approve'
                ? `Đã phê duyệt sửa điểm cho ${detail.maskedCode} và cập nhật xếp hạng.`
                : `Đã bác bỏ đề xuất sửa điểm cho ${detail.maskedCode}.`,
            )
            overrideForm.reset({ decision: 'approve', notes: '' })
          },
          onError: (err) => toast.error(getErrorMessage(err, 'Không thể xử lý đề xuất sửa điểm.')),
        },
      )
    })()
  }

  function executeFinalDecision(decision: FinalGateDecision, reason: string) {
    finalMutation.mutate(
      { screeningId: detail.id, input: { decision, reason: reason || undefined } },
      {
        onSuccess: () => {
          if (decision === 'FINAL_SHORTLISTED') {
            toast.success(`Đã chốt Pass vòng CV cho ${detail.maskedCode} — thông tin liên hệ (PII) đã được mở khoá.`)
          } else if (decision === 'FINAL_REJECTED') {
            toast.success(`Đã chốt Loại hồ sơ ${detail.maskedCode}.`)
          } else {
            toast.success(`Đã trả lại hồ sơ ${detail.maskedCode} cho Recruiter thẩm định lại.`)
          }
          setConfirmGate(null)
          finalForm.reset({ decision: 'FINAL_SHORTLISTED', reason: '' })
          onFinalized?.(decision)
        },
        onError: (err) => {
          setConfirmGate(null)
          toast.error(getErrorMessage(err, 'Không thể chốt phê duyệt cuối cùng.'))
        },
      },
    )
  }

  function requestFinal(decision: FinalGateDecision) {
    setSelectedGate(decision)
    finalForm.setValue('decision', decision)
    void finalForm.handleSubmit((values) => {
      if (decision === 'FINAL_SHORTLISTED' || decision === 'FINAL_REJECTED') {
        setConfirmGate({ decision, reason: values.reason })
      } else {
        executeFinalDecision(decision, values.reason)
      }
    })()
  }

  return (
    <>
      <div className="space-y-4 rounded-lg border p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <ShieldCheck className="size-4 text-primary" /> Cổng phê duyệt cuối cùng (Final HITL Gate · UC-12 & UC-13)
          </h3>
          <HitlStatusBadge status={detail.hitlStatus} compact />
        </div>

        {/* Tóm tắt đề xuất hiện tại của Recruiter (Maker) */}
        {detail.proposal && (
          <div className="rounded-md border bg-muted/30 p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-1">
              <span className="font-semibold text-foreground">
                Sơ duyệt của Recruiter ({detail.proposal.proposedByName ?? 'Recruiter'}):
              </span>
              {detail.proposal.proposedAt && (
                <span className="text-[11px] text-muted-foreground">{formatDateTime(detail.proposal.proposedAt)}</span>
              )}
            </div>
            <div className="mt-1 flex items-center gap-2">
              <Badge variant="outline" className="text-[11px]">
                {detail.proposal.action === 'PROPOSE_SHORTLIST' ? 'Đề xuất Shortlist' : 'Đề xuất Loại'}
              </Badge>
              {detail.proposal.reason && <span className="text-muted-foreground">{detail.proposal.reason}</span>}
            </div>
          </div>
        )}

        {/* Tóm tắt quyết định cuối gần nhất của HR Manager */}
        {detail.finalDecision && (
          <div className="rounded-md border bg-muted/20 p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-1">
              <span className="font-semibold text-foreground">
                Quyết định gần nhất ({detail.finalDecision.decidedByName ?? 'HR Manager'}):
              </span>
              {detail.finalDecision.decidedAt && (
                <span className="text-[11px] text-muted-foreground">
                  {formatDateTime(detail.finalDecision.decidedAt)}
                </span>
              )}
            </div>
            <p className="mt-1 text-muted-foreground">
              <strong className="text-foreground">{detail.finalDecision.decision}</strong>
              {detail.finalDecision.reason ? ` — ${detail.finalDecision.reason}` : ''}
            </p>
          </div>
        )}

        {/* Kiểm tra phân quyền Checker */}
        {!canCheck ? (
          <Alert>
            <Lock className="size-4" />
            <AlertTitle className="text-xs">Chỉ HR Manager (Checker) được chốt phê duyệt cuối</AlertTitle>
            <AlertDescription className="text-xs">
              Tài khoản hiện tại có vai trò Maker (Recruiter). Bạn có thể sơ duyệt và gửi yêu cầu sửa điểm; HR Manager sẽ
              duyệt sửa điểm và bấm chốt Final Shortlist / Loại / Trả lại.
            </AlertDescription>
          </Alert>
        ) : (
          <>
            {/* UC-12: Duyệt / Bác bỏ Draft Override đang chờ */}
            {pendingOverride && (
              <div className="space-y-3 rounded-lg border border-violet-300 bg-violet-50/40 p-3.5 dark:border-violet-900 dark:bg-violet-950/20">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-violet-800 dark:text-violet-300">
                    UC-12 · Đề xuất sửa điểm chờ duyệt từ {pendingOverride.requestedByName ?? 'Recruiter'}
                  </span>
                  {pendingOverride.requestedAt && (
                    <span className="text-[11px] text-muted-foreground">
                      {formatDateTime(pendingOverride.requestedAt)}
                    </span>
                  )}
                </div>

                <div className="grid grid-cols-6 gap-1.5 rounded-md border bg-background p-2 text-center text-[11px]">
                  <div className="font-medium text-muted-foreground">Trụ cột</div>
                  <div className="font-medium text-muted-foreground">Kỹ năng</div>
                  <div className="font-medium text-muted-foreground">KNh</div>
                  <div className="font-medium text-muted-foreground">Học vấn</div>
                  <div className="font-medium text-muted-foreground">Lĩnh vực</div>
                  <div className="font-medium text-muted-foreground">Tổng</div>

                  <div className="text-left font-medium text-muted-foreground">AI gốc</div>
                  <div className="font-mono">{pendingOverride.originalScores.skillScore.toFixed(1)}</div>
                  <div className="font-mono">{pendingOverride.originalScores.experienceScore.toFixed(1)}</div>
                  <div className="font-mono">{pendingOverride.originalScores.educationScore.toFixed(1)}</div>
                  <div className="font-mono">{pendingOverride.originalScores.domainScore.toFixed(1)}</div>
                  <div className="font-mono font-semibold">{pendingOverride.originalScores.overallScore.toFixed(1)}</div>

                  <div className="text-left font-medium text-violet-700 dark:text-violet-300">Đề xuất</div>
                  <div className="font-mono font-semibold">{pendingOverride.proposedScores.skillScore.toFixed(1)}</div>
                  <div className="font-mono font-semibold">
                    {pendingOverride.proposedScores.experienceScore.toFixed(1)}
                  </div>
                  <div className="font-mono font-semibold">
                    {pendingOverride.proposedScores.educationScore.toFixed(1)}
                  </div>
                  <div className="font-mono font-semibold">{pendingOverride.proposedScores.domainScore.toFixed(1)}</div>
                  <div className="font-mono font-bold text-violet-700 dark:text-violet-300">
                    {pendingOverride.proposedScores.overallScore.toFixed(1)}
                  </div>
                </div>

                <div className="rounded-md bg-background/80 p-2.5 text-xs">
                  <span className="font-medium text-muted-foreground">Giải trình của Recruiter: </span>
                  <span className="text-foreground">{pendingOverride.reason}</span>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="override-decision-notes" className="text-xs">
                    Nhận xét của HR Manager (bắt buộc nếu bác bỏ)
                  </Label>
                  <Textarea
                    id="override-decision-notes"
                    rows={2}
                    placeholder="Ghi nhận xét về đề xuất sửa điểm..."
                    disabled={disabled || overrideMutation.isPending}
                    {...overrideForm.register('notes')}
                  />
                  {overrideForm.formState.errors.notes && (
                    <p className="text-xs text-destructive">{overrideForm.formState.errors.notes.message}</p>
                  )}
                </div>

                <div className="flex flex-wrap justify-end gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    disabled={disabled || overrideMutation.isPending}
                    onClick={() => submitOverride('reject')}
                  >
                    {overrideMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
                    <ThumbsDown className="mr-1.5 size-3.5" /> Bác bỏ sửa điểm
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    disabled={disabled || overrideMutation.isPending}
                    onClick={() => submitOverride('approve')}
                  >
                    {overrideMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
                    <ThumbsUp className="mr-1.5 size-3.5" /> Duyệt & Cập nhật điểm
                  </Button>
                </div>
              </div>
            )}

            <Separator />

            {/* UC-13: Final HITL Decision Gate */}
            <div className="space-y-3">
              {pendingOverride && (
                <Alert className="border-amber-200 bg-amber-50/70 dark:border-amber-900 dark:bg-amber-950/30">
                  <AlertTriangle className="size-4 text-amber-600" />
                  <AlertTitle className="text-xs text-amber-800 dark:text-amber-300">
                    Cần xử lý đề xuất sửa điểm trước khi chốt
                  </AlertTitle>
                  <AlertDescription className="text-xs text-amber-800 dark:text-amber-300">
                    Vui lòng bấm <strong>Duyệt</strong> hoặc <strong>Bác bỏ</strong> yêu cầu sửa điểm ở trên trước khi
                    chốt Shortlist / Loại. Bạn vẫn có thể bấm Trả lại sơ duyệt.
                  </AlertDescription>
                </Alert>
              )}

              <div className="space-y-1.5">
                <Label htmlFor="final-gate-reason" className="text-xs">
                  Nhận xét chốt duyệt (bắt buộc khi Chốt Loại hoặc Trả lại sơ duyệt)
                </Label>
                <Textarea
                  id="final-gate-reason"
                  rows={2}
                  placeholder="Ghi lý do chốt phê duyệt cuối cùng hoặc yêu cầu Recruiter kiểm chứng thêm..."
                  disabled={disabled || finalMutation.isPending}
                  {...finalForm.register('reason')}
                />
                {finalForm.formState.errors.reason && (
                  <p className="text-xs text-destructive">{finalForm.formState.errors.reason.message}</p>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={disabled || finalMutation.isPending}
                  onClick={() => requestFinal('RETURN_TO_PENDING')}
                >
                  {finalMutation.isPending && selectedGate === 'RETURN_TO_PENDING' && (
                    <Spinner className="mr-1.5 size-3.5" />
                  )}
                  <RotateCcw className="mr-1.5 size-3.5" /> Trả lại sơ duyệt
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="destructive"
                  disabled={disabled || finalMutation.isPending || Boolean(pendingOverride)}
                  onClick={() => requestFinal('FINAL_REJECTED')}
                >
                  {finalMutation.isPending && selectedGate === 'FINAL_REJECTED' && (
                    <Spinner className="mr-1.5 size-3.5" />
                  )}
                  <XCircle className="mr-1.5 size-3.5" /> Chốt Loại (Reject)
                </Button>
                <Button
                  type="button"
                  size="sm"
                  className={cn('bg-emerald-600 text-primary-foreground hover:bg-emerald-700')}
                  disabled={disabled || finalMutation.isPending || Boolean(pendingOverride)}
                  onClick={() => requestFinal('FINAL_SHORTLISTED')}
                >
                  {finalMutation.isPending && selectedGate === 'FINAL_SHORTLISTED' ? (
                    <Spinner className="mr-1.5 size-3.5" />
                  ) : (
                    <Unlock className="mr-1.5 size-3.5" />
                  )}
                  <CheckCircle2 className="mr-1 size-3.5" /> Chốt Shortlist & Mở PII
                </Button>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Confirmation Gate Dialog cho FINAL_SHORTLISTED (mở khoá PII) và FINAL_REJECTED */}
      <AlertDialog open={confirmGate !== null} onOpenChange={(open) => !open && setConfirmGate(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {confirmGate?.decision === 'FINAL_SHORTLISTED'
                ? `Xác nhận chốt Shortlist cho ${detail.maskedCode}?`
                : `Xác nhận chốt Loại hồ sơ ${detail.maskedCode}?`}
            </AlertDialogTitle>
            <AlertDialogDescription className="space-y-2 text-xs">
              {confirmGate?.decision === 'FINAL_SHORTLISTED' ? (
                <>
                  <p>
                    Hồ sơ đạt <strong>{detail.overallScore.toFixed(1)} / 100</strong> điểm sẽ chuyển sang trạng thái{' '}
                    <strong>FINAL_SHORTLISTED</strong>, mở khoá thông tin liên hệ (PII) và ghi dấu vết vào Audit Log.
                  </p>
                  {detail.warningFlags.length > 0 && (
                    <p className="font-medium text-amber-700 dark:text-amber-400">
                      Lưu ý: Hồ sơ này đang có {detail.warningFlags.length} cờ cảnh báo. Hãy chắc chắn bạn đã kiểm chứng
                      trên CV gốc.
                    </p>
                  )}
                </>
              ) : (
                <p>
                  Hồ sơ <strong>{detail.maskedCode}</strong> sẽ chuyển sang trạng thái <strong>FINAL_REJECTED</strong>{' '}
                  và tiếp tục ẩn danh PII. Lý do: "{confirmGate?.reason}".
                </p>
              )}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={finalMutation.isPending}>Huỷ</AlertDialogCancel>
            <AlertDialogAction
              disabled={finalMutation.isPending}
              onClick={(e) => {
                e.preventDefault()
                if (confirmGate) executeFinalDecision(confirmGate.decision, confirmGate.reason)
              }}
            >
              {finalMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
              {confirmGate?.decision === 'FINAL_SHORTLISTED' ? 'Xác nhận Chốt & Mở PII' : 'Xác nhận Chốt Loại'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}
