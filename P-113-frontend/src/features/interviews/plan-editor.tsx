import { useEffect, useState } from 'react'
import { useFieldArray, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowDown, ArrowUp, Plus, Save, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { getErrorMessage } from '@/api/api-error'
import { interviewPlanSchema } from '@/lib/validation'
import type { InterviewContent, InterviewEnvelope } from '@/types/interviews'

interface Props {
  content: InterviewContent
  version: number
  disabled: boolean
  onSave: (content: InterviewContent, version: number) => Promise<InterviewEnvelope>
  onDirtyChange: (dirty: boolean) => void
}

export default function PlanEditor({ content, version, disabled, onSave, onDirtyChange }: Props) {
  const [baseVersion, setBaseVersion] = useState(version)
  const [message, setMessage] = useState('')
  const [confirmDiscard, setConfirmDiscard] = useState(false)
  const form = useForm<InterviewContent>({ resolver: zodResolver(interviewPlanSchema), defaultValues: content })
  const questions = useFieldArray({ control: form.control, name: 'questions' })
  const agenda = useFieldArray({ control: form.control, name: 'agenda' })
  const isDirty = form.formState.isDirty
  useEffect(() => { onDirtyChange(isDirty) }, [isDirty, onDirtyChange])
  function discardChanges() {
    form.reset(content)
    setBaseVersion(version)
    setMessage('Đã tải bản đã lưu.')
  }
  async function submit(values: InterviewContent) {
    setMessage('')
    try {
      const response = await onSave({ ...values, questions: values.questions.map((q, i) => ({ ...q, orderIndex: i })) }, baseVersion)
      if (response.activePlan) form.reset(response.activePlan)
      setBaseVersion(response.activeVersion)
      setMessage('Đã lưu kế hoạch và câu hỏi.')
    } catch (error) { setMessage(getErrorMessage(error, 'Không lưu được. Bản đang sửa được giữ lại; hãy tải bản mới trước khi tiếp tục.')) }
  }
  return <form onSubmit={form.handleSubmit(submit)} className="space-y-5">
    <div className="flex flex-wrap items-center gap-3">
      <Label htmlFor="interview-duration">Thời lượng (phút)</Label>
      <Input id="interview-duration" type="number" className="w-24" {...form.register('durationMinutes')} disabled={disabled} />
      <span className="text-sm text-muted-foreground" role="status">{isDirty ? 'Có thay đổi chưa lưu' : baseVersion !== version ? 'Có phiên bản mới' : 'Đã lưu'}</span>
      {(isDirty || baseVersion !== version) && <Button type="button" variant="outline" className="ml-auto" onClick={() => isDirty ? setConfirmDiscard(true) : discardChanges()}>{baseVersion !== version ? 'Tải phiên bản mới' : 'Hủy thay đổi'}</Button>}
    </div>
    <AlertDialog open={confirmDiscard} onOpenChange={setConfirmDiscard}>
      <AlertDialogContent>
        <AlertDialogHeader><AlertDialogTitle>Hủy các thay đổi chưa lưu?</AlertDialogTitle><AlertDialogDescription>Các chỉnh sửa chưa lưu sẽ bị bỏ và kế hoạch sẽ trở về phiên bản đã lưu. Bạn không thể khôi phục các chỉnh sửa này.</AlertDialogDescription></AlertDialogHeader>
        <AlertDialogFooter><AlertDialogCancel>Tiếp tục chỉnh sửa</AlertDialogCancel><AlertDialogAction onClick={() => { discardChanges(); toast.success('Đã hủy các thay đổi chưa lưu.') }}>Xác nhận hủy thay đổi</AlertDialogAction></AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
    <details className="space-y-2 rounded-lg border p-4" open={Boolean(form.formState.errors.agenda)}>
      <summary className="cursor-pointer font-semibold">Lịch trình buổi phỏng vấn</summary>
      {agenda.fields.map((block, index) => <div key={block.id} className="flex gap-2">
        <Input aria-label={`Nội dung phần ${index + 1}`} {...form.register(`agenda.${index}.title`)} disabled={disabled} />
        <Input aria-label={`Số phút phần ${index + 1}`} className="w-24" type="number" {...form.register(`agenda.${index}.durationMinutes`)} disabled={disabled} />
        <Button type="button" variant="ghost" disabled={disabled || agenda.fields.length < 2} onClick={() => agenda.remove(index)} aria-label="Xóa phần"><Trash2 className="size-4" /></Button>
      </div>)}
      <Button type="button" size="sm" variant="outline" disabled={disabled} onClick={() => agenda.append({ title: '', durationMinutes: 5 })}><Plus className="mr-2 size-4" />Thêm phần</Button>
    </details>
    <section className="space-y-3">
      <h3 className="font-semibold">Câu hỏi cá nhân hóa ({questions.fields.length}/8)</h3>
      <p className="text-sm text-muted-foreground">Dùng mũi tên để sắp xếp thứ tự câu hỏi khi xuất PDF.</p>
      {questions.fields.map((question, index) => <article key={question.id} className="space-y-3 rounded-lg border bg-card p-4">
        <div className="flex items-center justify-between"><h4 className="font-medium">Câu {index + 1}</h4><div className="flex gap-1">
          <Button type="button" size="icon" variant="ghost" disabled={disabled || index === 0} onClick={() => questions.move(index, index - 1)} aria-label={`Đưa câu ${index + 1} lên`} title="Đưa câu hỏi lên"><ArrowUp className="size-4" /></Button>
          <Button type="button" size="icon" variant="ghost" disabled={disabled || index === questions.fields.length - 1} onClick={() => questions.move(index, index + 1)} aria-label={`Đưa câu ${index + 1} xuống`} title="Đưa câu hỏi xuống"><ArrowDown className="size-4" /></Button>
          <Button type="button" size="icon" variant="ghost" disabled={disabled || questions.fields.length <= 5} onClick={() => questions.remove(index)} aria-label="Xóa câu"><Trash2 className="size-4" /></Button>
        </div></div>
        <label className="block space-y-1 text-sm font-medium">Câu hỏi<Textarea aria-label={`Câu hỏi ${index + 1}`} {...form.register(`questions.${index}.questionText`)} disabled={disabled} /></label>
        <details className="rounded-md bg-muted/40 p-3" open={Boolean(form.formState.errors.questions?.[index])}>
          <summary className="cursor-pointer text-sm font-medium">Chi tiết và tiêu chí đánh giá</summary>
          <div className="mt-3 space-y-3">
        <div className="grid gap-3 md:grid-cols-2">
          <label className="space-y-1 text-sm">Trọng tâm<Input {...form.register(`questions.${index}.targetSkillOrGap`)} disabled={disabled} /></label>
          <label className="space-y-1 text-sm">Loại câu hỏi<select className="h-9 w-full rounded-md border bg-background px-2" {...form.register(`questions.${index}.category`)} disabled={disabled}>
            <option value="technical_depth">Đào sâu kỹ thuật</option><option value="missing_skill">Kiểm chứng kỹ năng</option><option value="project_probe">Dự án</option>
            <option value="timeline_verification">Làm rõ timeline</option><option value="document_clarification">Làm rõ chứng từ</option><option value="compensation_expectation">Kỳ vọng đãi ngộ</option>
          </select></label>
        </div>
        <label className="block space-y-1 text-sm">Lý do hỏi<Textarea {...form.register(`questions.${index}.rationale`)} disabled={disabled} /></label>
        <label className="block space-y-1 text-sm">Câu trích dẫn căn cứ<Textarea {...form.register(`questions.${index}.contextCitation`)} disabled={disabled} /></label>
        <label className="block space-y-1 text-sm">Nguồn<select className="ml-3 rounded-md border bg-background px-2 py-1" {...form.register(`questions.${index}.citationSource`)} disabled={disabled}><option value="cv">CV</option><option value="jd">JD</option><option value="none">Không cần (đãi ngộ)</option></select></label>
        <div className="grid gap-3 md:grid-cols-3">{(['poor', 'acceptable', 'excellent'] as const).map((level, i) => <label key={level} className="space-y-1 text-sm">{['Chưa đạt', 'Đạt', 'Tốt'][i]}<Textarea {...form.register(`questions.${index}.evaluationRubric.${level}`)} disabled={disabled} /></label>)}</div>
          </div>
        </details>
      </article>)}
      <Button type="button" variant="outline" disabled={disabled || questions.fields.length >= 8} onClick={() => questions.append({ category: 'technical_depth', questionText: '', rationale: '', targetSkillOrGap: '', contextCitation: '', citationSource: 'cv', evaluationRubric: { poor: '', acceptable: '', excellent: '' }, orderIndex: questions.fields.length })}><Plus className="mr-2 size-4" />Thêm câu hỏi</Button>
    </section>
    <label className="block space-y-1 text-sm">Ghi chú hội đồng<Textarea {...form.register('notes')} disabled={disabled} /></label>
    {Object.keys(form.formState.errors).length > 0 && <p role="alert" className="text-sm text-destructive">Kiểm tra trường bắt buộc, tối thiểu 5 câu và tổng thời lượng agenda.</p>}
    {message && <p role="status" className="text-sm">{message}</p>}
    <div className="sticky bottom-0 z-10 flex flex-wrap items-center justify-end gap-3 border-t bg-card py-3"><span className="mr-auto text-sm text-muted-foreground">{isDirty ? 'Có thay đổi chưa lưu' : 'Đã lưu'}</span><Button type="submit" disabled={disabled || !isDirty || form.formState.isSubmitting}><Save className="mr-2 size-4" />{form.formState.isSubmitting ? 'Đang lưu…' : 'Lưu thay đổi'}</Button></div>
  </form>
}
