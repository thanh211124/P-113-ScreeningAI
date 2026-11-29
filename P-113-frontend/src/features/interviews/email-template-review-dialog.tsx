import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Spinner } from '@/components/ui/spinner'
import { reviewTeamEmailTemplate } from '@/api/interview-emails'
import { getErrorMessage } from '@/api/api-error'
import { useEmailTemplates } from '@/hooks/use-interview-emails'
import { useAuth } from '@/hooks/use-auth'

interface EmailTemplateReviewDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export default function EmailTemplateReviewDialog({ open, onOpenChange }: EmailTemplateReviewDialogProps) {
  const queryClient = useQueryClient()
  const { user } = useAuth()
  const pendingQuery = useEmailTemplates({ scope: 'pending' }, open)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [rejectReason, setRejectReason] = useState('')

  const items = pendingQuery.data ?? []
  const active = items.find((i) => i.id === selectedId) ?? items[0] ?? null
  const isSelfProposed = Boolean(active && user?.id && active.ownerId === user.id)

  const reviewMutation = useMutation({
    mutationFn: ({ decision }: { decision: 'approve' | 'reject' }) =>
      reviewTeamEmailTemplate(active!.id, {
        decision,
        reason: decision === 'reject' ? rejectReason.trim() : undefined,
      }),
    onSuccess: (_res, vars) => {
      setRejectReason('')
      void queryClient.invalidateQueries({ queryKey: ['email-templates'] })
      toast.success(vars.decision === 'approve' ? 'Đã duyệt và phát hành mẫu cho cả team.' : 'Đã từ chối mẫu.')
    },
    onError: (err) => {
      toast.error(getErrorMessage(err, 'Không thể xử lý duyệt mẫu.'))
    },
  })

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex h-[82vh] max-w-[94vw] flex-col gap-0 overflow-hidden p-0 sm:max-w-3xl">
        <DialogHeader className="shrink-0 border-b px-6 py-4">
          <DialogTitle className="flex items-center gap-2 text-lg font-bold">
            <ShieldCheck className="size-5 text-[#0E7C5A]" />
            Duyệt mẫu cho cả team
          </DialogTitle>
          <DialogDescription className="text-xs">
            Kiểm tra nội dung và biến động trước khi phát hành mẫu cho toàn bộ team HR.
          </DialogDescription>
        </DialogHeader>

        {pendingQuery.isLoading ? (
          <div className="flex flex-1 items-center justify-center gap-2 text-sm text-muted-foreground">
            <Spinner className="size-5" /> Đang tải danh sách mẫu chờ duyệt...
          </div>
        ) : items.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 p-8 text-center text-sm text-muted-foreground">
            <CheckCircle2 className="size-8 text-[#0E7C5A]" />
            <span>Hiện không có mẫu team nào đang chờ duyệt.</span>
          </div>
        ) : (
          <div className="grid min-h-0 flex-1 divide-x md:grid-cols-[240px_1fr]">
            <ScrollArea className="bg-muted/20 p-3">
              <div className="space-y-2">
                {items.map((tpl) => (
                  <button
                    key={tpl.id}
                    type="button"
                    onClick={() => setSelectedId(tpl.id)}
                    className={`w-full rounded-lg border p-2.5 text-left text-xs transition ${
                      active?.id === tpl.id ? 'border-[#0E7C5A] bg-[#E3F4EC]/60' : 'bg-background hover:bg-muted/30'
                    }`}
                  >
                    <div className="font-semibold text-foreground">{tpl.name}</div>
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      {tpl.ownerName || 'Thành viên HR'} · v{tpl.version}
                    </div>
                  </button>
                ))}
              </div>
            </ScrollArea>

            {active && (
              <div className="flex min-h-0 flex-col">
                <ScrollArea className="min-h-0 flex-1 p-5">
                  <div className="space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-base font-bold">{active.name}</h3>
                      <Badge className="bg-[#FFF3DC] text-[#6B4200] hover:bg-[#FFF3DC]">
                        Chờ duyệt · v{active.version}
                      </Badge>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      Người đề xuất: <strong>{active.ownerName || 'Thành viên HR'}</strong> · Khi duyệt, mẫu sẽ khả dụng cho cả team.
                    </p>

                    <div className="space-y-2 rounded-xl border bg-muted/20 p-4 text-xs">
                      <div className="font-bold text-[#0B5E44]">Nội dung mẫu đề xuất</div>
                      <div className="font-semibold text-foreground">{active.subjectTpl}</div>
                      <pre className="whitespace-pre-wrap font-sans leading-relaxed text-foreground">
                        {active.bodyTpl}
                      </pre>
                    </div>

                    <div className="rounded-xl border p-3 text-xs">
                      <div className="mb-1 font-bold text-[#0B5E44]">Kiểm tra tự động</div>
                      <div className="text-[#0B5E44]">✓ Không có email hay SĐT thật trong mẫu</div>
                    </div>

                    <div className="space-y-1.5">
                      <Label className="text-xs font-semibold">Lý do từ chối (bắt buộc nếu từ chối)</Label>
                      <Input
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                        placeholder="Ví dụ: thiếu biến hạn phản hồi"
                        className="text-xs"
                      />
                    </div>
                  </div>
                </ScrollArea>

                <div className="flex shrink-0 items-center justify-between gap-2 border-t px-5 py-3">
                  <span className="text-xs text-muted-foreground">
                    {isSelfProposed
                      ? 'Người đề xuất không tự duyệt mẫu của mình.'
                      : 'Chỉ HR Manager / Admin được duyệt.'}
                  </span>
                  <div className="flex gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      disabled={isSelfProposed || !rejectReason.trim() || reviewMutation.isPending}
                      onClick={() => reviewMutation.mutate({ decision: 'reject' })}
                    >
                      Từ chối
                    </Button>
                    <Button
                      type="button"
                      className="bg-[#0E7C5A] text-white hover:bg-[#0B5E44]"
                      disabled={isSelfProposed || reviewMutation.isPending}
                      onClick={() => reviewMutation.mutate({ decision: 'approve' })}
                    >
                      {reviewMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
                      Duyệt và phát hành
                    </Button>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
