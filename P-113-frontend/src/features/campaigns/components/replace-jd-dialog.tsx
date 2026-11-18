import { useState } from 'react'
import { FileUp } from 'lucide-react'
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
import { Spinner } from '@/components/ui/spinner'
import JDSourceInput from '@/features/campaigns/components/jd-source-input'
import { getErrorMessage } from '@/api/api-error'
import { useReplaceCampaignJD } from '@/hooks/use-campaigns'
import type { JDSource } from '@/types/api'

interface ReplaceJDDialogProps {
  campaignId: string
  disabled?: boolean
}

export default function ReplaceJDDialog({ campaignId, disabled }: ReplaceJDDialogProps) {
  const [open, setOpen] = useState(false)
  const [source, setSource] = useState<JDSource | null>(null)
  const [error, setError] = useState<string | undefined>()
  const replace = useReplaceCampaignJD(campaignId)

  function handleSubmit() {
    if (!source) {
      setError('Vui lòng tải file JD hoặc dán nội dung JD')
      return
    }
    replace.mutate(source, {
      onSuccess: () => {
        toast.success('Đã cập nhật JD và bóc tách lại tiêu chí')
        setOpen(false)
      },
      onError: (err) => toast.error(getErrorMessage(err)),
    })
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (next) {
          setSource(null)
          setError(undefined)
        }
        setOpen(next)
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" disabled={disabled}>
          <FileUp /> Thay JD
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Thay Job Description</DialogTitle>
          <DialogDescription>
            JD mới sẽ được bóc tách lại toàn bộ; các chỉnh sửa kỹ năng thủ công trước đó sẽ bị ghi đè.
          </DialogDescription>
        </DialogHeader>
        {/* key: mount lại để xoá file/text cũ mỗi lần mở dialog */}
        <JDSourceInput
          key={String(open)}
          onChange={(s) => {
            setSource(s)
            setError(undefined)
          }}
          disabled={replace.isPending}
          error={error}
        />
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => setOpen(false)} disabled={replace.isPending}>
            Huỷ
          </Button>
          <Button type="button" onClick={handleSubmit} disabled={replace.isPending}>
            {replace.isPending && <Spinner className="size-4" />} Tải lên & phân tích
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
