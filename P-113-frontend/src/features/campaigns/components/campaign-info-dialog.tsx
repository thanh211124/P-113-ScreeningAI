import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Pencil } from 'lucide-react'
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
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { getErrorMessage } from '@/api/api-error'
import { useUpdateCampaign } from '@/hooks/use-campaigns'
import { campaignInfoSchema, type CampaignInfoInput } from '@/lib/validation'
import type { CampaignDetail } from '@/types/api'

interface CampaignInfoDialogProps {
  campaign: CampaignDetail
  disabled?: boolean
}

function toFormValues(c: CampaignDetail): CampaignInfoInput {
  return {
    name: c.name,
    description: c.description ?? '',
    startDate: c.startDate ?? '',
    endDate: c.endDate ?? '',
  }
}

export default function CampaignInfoDialog({ campaign, disabled }: CampaignInfoDialogProps) {
  const [open, setOpen] = useState(false)
  const update = useUpdateCampaign(campaign.id)
  const form = useForm<CampaignInfoInput>({
    resolver: zodResolver(campaignInfoSchema),
    defaultValues: toFormValues(campaign),
  })
  const { errors } = form.formState

  const onSubmit = form.handleSubmit((values) => {
    update.mutate(
      {
        name: values.name,
        description: values.description || null,
        startDate: values.startDate || null,
        endDate: values.endDate || null,
      },
      {
        onSuccess: () => {
          toast.success('Đã cập nhật thông tin đợt tuyển dụng')
          setOpen(false)
        },
        onError: (err) => toast.error(getErrorMessage(err)),
      },
    )
  })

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
          <Pencil /> Sửa thông tin
        </Button>
      </DialogTrigger>
      <DialogContent>
        <form onSubmit={onSubmit} noValidate className="space-y-4">
          <DialogHeader>
            <DialogTitle>Sửa thông tin đợt tuyển dụng</DialogTitle>
            <DialogDescription>{campaign.code}</DialogDescription>
          </DialogHeader>
          <FieldGroup>
            <Field data-invalid={Boolean(errors.name)}>
              <FieldLabel htmlFor="edit-name">Tên đợt *</FieldLabel>
              <Input id="edit-name" aria-invalid={Boolean(errors.name)} {...form.register('name')} />
              <FieldError errors={[errors.name]} />
            </Field>
            <Field data-invalid={Boolean(errors.description)}>
              <FieldLabel htmlFor="edit-description">Mô tả</FieldLabel>
              <Textarea id="edit-description" rows={3} {...form.register('description')} />
              <FieldError errors={[errors.description]} />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field>
                <FieldLabel htmlFor="edit-start">Ngày bắt đầu</FieldLabel>
                <Input id="edit-start" type="date" {...form.register('startDate')} />
              </Field>
              <Field data-invalid={Boolean(errors.endDate)}>
                <FieldLabel htmlFor="edit-end">Ngày kết thúc</FieldLabel>
                <Input id="edit-end" type="date" aria-invalid={Boolean(errors.endDate)} {...form.register('endDate')} />
                <FieldError errors={[errors.endDate]} />
              </Field>
            </div>
          </FieldGroup>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)} disabled={update.isPending}>
              Huỷ
            </Button>
            <Button type="submit" disabled={update.isPending}>
              {update.isPending && <Spinner className="size-4" />} Lưu
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
