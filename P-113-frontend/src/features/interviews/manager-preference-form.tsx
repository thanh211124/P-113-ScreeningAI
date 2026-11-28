import { useEffect } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { getErrorMessage } from '@/api/api-error'
import { useManagerPreference } from '@/hooks/use-interviews'
import { managerPreferenceSchema } from '@/lib/validation'

interface Props { campaignId: string; screeningId: string; disabled: boolean; suggestedTopics: string[] }
type FormValues = z.input<typeof managerPreferenceSchema>
type ParsedValues = z.output<typeof managerPreferenceSchema>

export default function ManagerPreferenceForm({ campaignId, screeningId, disabled, suggestedTopics }: Props) {
  const { preference, save } = useManagerPreference(campaignId, screeningId)
  const form = useForm<FormValues, unknown, ParsedValues>({
    resolver: zodResolver(managerPreferenceSchema),
    defaultValues: { topicsText: '', interviewStyle: '', evaluationFocus: '' },
  })
  const { reset } = form

  useEffect(() => {
    if (preference.data) reset({
      topicsText: preference.data.priorityTopics.join('\n'),
      interviewStyle: preference.data.interviewStyle,
      evaluationFocus: preference.data.evaluationFocus,
    })
  }, [preference.data, reset])

  if (preference.isLoading) return <Skeleton className="h-48 w-full" />
  if (preference.isError) return <div role="alert" className="text-sm text-destructive">{getErrorMessage(preference.error, 'Không tải được tiêu chí ưu tiên.')} <Button variant="outline" size="sm" onClick={() => void preference.refetch()}>Thử lại</Button></div>

  const canEdit = Boolean(preference.data?.canEdit) && !disabled
  return <form className="space-y-4" onSubmit={form.handleSubmit(async (values) => {
    try {
      await save.mutateAsync({ priorityTopics: values.topicsText, interviewStyle: values.interviewStyle, evaluationFocus: values.evaluationFocus })
      toast.success('Đã lưu tiêu chí ưu tiên cho các cuộc phỏng vấn sau.')
    } catch (error) {
      toast.error(getErrorMessage(error, 'Không lưu được tiêu chí ưu tiên.'))
    }
  })}>
    <p className="text-sm text-muted-foreground">Áp dụng cho người chốt shortlist trong phòng ban {preference.data?.department}. Chỉ dùng tiêu chí liên quan đến năng lực và yêu cầu JD. Sau khi lưu, sinh lại kế hoạch để áp dụng.</p>
    {!preference.data?.canEdit && <p role="status" className="text-sm text-muted-foreground">Chỉ tài khoản HR Manager đã chốt shortlist cho ứng viên này được sửa tiêu chí.</p>}
    <div className="space-y-1"><label htmlFor="preference-topics" className="text-sm font-medium">Chủ đề ưu tiên (mỗi dòng một chủ đề, tối đa 8)</label><Textarea id="preference-topics" rows={4} disabled={!canEdit} {...form.register('topicsText')} />{form.formState.errors.topicsText && <p role="alert" className="text-sm text-destructive">Mỗi chủ đề tối đa 100 ký tự; tối đa 8 chủ đề.</p>}</div>
    {canEdit && suggestedTopics.length > 0 && <Button type="button" variant="outline" onClick={() => {
      const current = form.getValues('topicsText').split('\n').map((item) => item.trim()).filter(Boolean)
      const merged = [...current]
      for (const topic of suggestedTopics) {
        if (merged.length >= 8) break
        if (!merged.some((item) => item.toLocaleLowerCase() === topic.toLocaleLowerCase())) merged.push(topic)
      }
      form.setValue('topicsText', merged.join('\n'), { shouldDirty: true, shouldValidate: true })
    }}>Gợi ý chủ đề từ kế hoạch đã sửa</Button>}
    <div className="space-y-1"><label htmlFor="preference-style" className="text-sm font-medium">Phong cách phỏng vấn</label><Input id="preference-style" disabled={!canEdit} placeholder="Ví dụ: hỏi tình huống xử lý sự cố thực tế" {...form.register('interviewStyle')} />{form.formState.errors.interviewStyle && <p role="alert" className="text-sm text-destructive">Tối đa 500 ký tự.</p>}</div>
    <div className="space-y-1"><label htmlFor="preference-focus" className="text-sm font-medium">Trọng tâm đánh giá</label><Textarea id="preference-focus" rows={3} disabled={!canEdit} placeholder="Ví dụ: cách kiểm chứng kết quả và viết test" {...form.register('evaluationFocus')} />{form.formState.errors.evaluationFocus && <p role="alert" className="text-sm text-destructive">Tối đa 500 ký tự.</p>}</div>
    {canEdit && <Button type="submit" disabled={save.isPending}>{save.isPending ? 'Đang lưu…' : 'Lưu tiêu chí ưu tiên'}</Button>}
  </form>
}
