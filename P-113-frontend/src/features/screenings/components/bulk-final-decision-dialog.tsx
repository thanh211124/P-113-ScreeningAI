import { useEffect } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { CheckCircle2, RotateCcw, XCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { finalDecisionSchema, type FinalDecisionFormInput } from '@/lib/validation'
import type { FinalGateDecision } from '@/types/api'

interface BulkFinalDecisionDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  decision: FinalGateDecision
  count: number
  isPending?: boolean
  onSubmitDecision: (data: FinalDecisionFormInput) => void
}

const DECISION_COPY: Record<
  FinalGateDecision,
  { title: string; desc: string; button: string; requireReason: boolean }
> = {
  FINAL_SHORTLISTED: {
    title: 'Chốt Shortlist hàng loạt (FINAL_SHORTLISTED)',
    desc: 'Hồ sơ đạt duyệt sẽ chuyển sang Shortlist và mở khoá thông tin liên hệ (PII). Hồ sơ còn đề xuất sửa điểm chờ duyệt sẽ bị bỏ qua.',
    button: 'Xác nhận Chốt Shortlist',
    requireReason: false,
  },
  FINAL_REJECTED: {
    title: 'Chốt Loại hàng loạt (FINAL_REJECTED)',
    desc: 'Các hồ sơ được chọn sẽ chuyển sang trạng thái Đã chốt Loại và tiếp tục ẩn danh PII.',
    button: 'Xác nhận Chốt Loại',
    requireReason: true,
  },
  RETURN_TO_PENDING: {
    title: 'Trả lại sơ duyệt hàng loạt (RETURN_TO_PENDING)',
    desc: 'Các hồ sơ được chọn sẽ trả về hàng đợi để Recruiter thẩm định bổ sung theo phản hồi của bạn.',
    button: 'Xác nhận Trả lại',
    requireReason: true,
  },
}

export default function BulkFinalDecisionDialog({
  open,
  onOpenChange,
  decision,
  count,
  isPending = false,
  onSubmitDecision,
}: BulkFinalDecisionDialogProps) {
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FinalDecisionFormInput>({
    resolver: zodResolver(finalDecisionSchema),
    defaultValues: { decision, reason: '' },
  })

  useEffect(() => {
    if (open) {
      reset({ decision, reason: '' })
    }
  }, [open, decision, reset])

  const copy = DECISION_COPY[decision]

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base">
            {decision === 'FINAL_SHORTLISTED' && <CheckCircle2 className="size-4 text-emerald-600" />}
            {decision === 'FINAL_REJECTED' && <XCircle className="size-4 text-destructive" />}
            {decision === 'RETURN_TO_PENDING' && <RotateCcw className="size-4 text-amber-600" />}
            {copy.title}
          </DialogTitle>
          <DialogDescription className="text-xs">
            Áp dụng cho <strong className="text-foreground">{count} hồ sơ</strong> đang chọn. {copy.desc}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit(onSubmitDecision)} className="space-y-4">
          <input type="hidden" {...register('decision')} />
          <div className="space-y-1.5">
            <Label htmlFor="bulk-final-reason" className="text-xs font-medium">
              Lý do / Phản hồi {copy.requireReason ? <span className="text-destructive">*</span> : '(Tuỳ chọn)'}
            </Label>
            <Textarea
              id="bulk-final-reason"
              rows={3}
              placeholder="Nhập ghi chú chốt phê duyệt của HR Manager..."
              disabled={isPending}
              {...register('reason')}
            />
            {errors.reason && <p className="text-xs text-destructive">{errors.reason.message}</p>}
          </div>

          <DialogFooter>
            <Button type="button" variant="outline" size="sm" onClick={() => onOpenChange(false)} disabled={isPending}>
              Huỷ
            </Button>
            <Button
              type="submit"
              size="sm"
              variant={decision === 'FINAL_REJECTED' ? 'destructive' : 'default'}
              disabled={isPending}
            >
              {isPending && <Spinner className="mr-1.5 size-3.5" />}
              {copy.button}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
