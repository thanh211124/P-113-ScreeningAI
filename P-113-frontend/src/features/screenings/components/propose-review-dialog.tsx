import { useEffect } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Send, ThumbsDown } from 'lucide-react'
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
import { proposeReviewSchema, type ProposeReviewFormInput } from '@/lib/validation'
import type { ProposeAction } from '@/types/api'

interface ProposeReviewDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  action: ProposeAction
  targetLabel: string
  isPending?: boolean
  onSubmitAction: (data: ProposeReviewFormInput) => void
}

export default function ProposeReviewDialog({
  open,
  onOpenChange,
  action,
  targetLabel,
  isPending = false,
  onSubmitAction,
}: ProposeReviewDialogProps) {
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<ProposeReviewFormInput>({
    resolver: zodResolver(proposeReviewSchema),
    defaultValues: { action, reason: '' },
  })

  useEffect(() => {
    if (open) {
      reset({ action, reason: '' })
    }
  }, [open, action, reset])

  const isReject = action === 'PROPOSE_REJECT'

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base">
            {isReject ? (
              <ThumbsDown className="size-4 text-orange-600" />
            ) : (
              <Send className="size-4 text-sky-600" />
            )}
            {isReject ? 'Đề xuất Loại hồ sơ (Propose Reject)' : 'Đề xuất Shortlist (Propose Shortlist)'}
          </DialogTitle>
          <DialogDescription className="text-xs">
            Đối tượng: <strong className="text-foreground">{targetLabel}</strong>. Thao tác này gửi đề xuất lên HR
            Manager phê duyệt cuối cùng (chưa mở khoá thông tin liên hệ PII).
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit(onSubmitAction)} className="space-y-4">
          <input type="hidden" {...register('action')} />
          <div className="space-y-1.5">
            <Label htmlFor="propose-reason" className="text-xs font-medium">
              Lý do giải trình {isReject ? <span className="text-destructive">*</span> : '(Khuyến nghị)'}
            </Label>
            <Textarea
              id="propose-reason"
              rows={3}
              placeholder={
                isReject
                  ? 'Nêu rõ căn cứ từ CV để HR Manager nắm được lý do đề xuất loại (tối thiểu 5 ký tự)...'
                  : 'Tóm tắt điểm nổi bật của ứng viên trình HR Manager phê duyệt...'
              }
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
              variant={isReject ? 'destructive' : 'default'}
              disabled={isPending}
            >
              {isPending && <Spinner className="mr-1.5 size-3.5" />}
              {isReject ? 'Gửi đề xuất Loại' : 'Gửi đề xuất Shortlist'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
