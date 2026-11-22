import { useState } from 'react'
import { useFieldArray, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowDown, ArrowUp, Plus, Save, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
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
}

export default function PlanEditor({ content, version, disabled, onSave }: Props) {
  const [baseVersion, setBaseVersion] = useState(version)
  const [message, setMessage] = useState('')
  const form = useForm<InterviewContent>({ resolver: zodResolver(interviewPlanSchema), defaultValues: content })
  const questions = useFieldArray({ control: form.control, name: 'questions' })
  const agenda = useFieldArray({ control: form.control, name: 'agenda' })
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
      <span className="text-sm text-muted-foreground">Bản đang sửa v{baseVersion} · Bản máy chủ v{version}</span>
      <Button type="button" variant="outline" onClick={() => { form.reset(content); setBaseVersion(version); setMessage('Đã tải bản máy chủ.') }}>Tải bản mới, bỏ bản đang sửa</Button>
    </div>
    <section className="space-y-2">
      <h3 className="font-semibold">Kế hoạch buổi phỏng vấn</h3>
      {agenda.fields.map((block, index) => <div key={block.id} className="flex gap-2">
        <Input aria-label={`Nội dung phần ${index + 1}`} {...form.register(`agenda.${index}.title`)} disabled={disabled} />
        <Input aria-label={`Số phút phần ${index + 1}`} className="w-24" type="number" {...form.register(`agenda.${index}.durationMinutes`)} disabled={disabled} />
        <Button type="button" variant="ghost" disabled={disabled || agenda.fields.length < 2} onClick={() => agenda.remove(index)} aria-label="Xóa phần"><Trash2 className="size-4" /></Button>
      </div>)}
      <Button type="button" size="sm" variant="outline" disabled={disabled} onClick={() => agenda.append({ title: '', durationMinutes: 5 })}><Plus className="mr-2 size-4" />Thêm phần</Button>
    </section>
    <section className="space-y-3">
      <h3 className="font-semibold">Câu hỏi cá nhân hóa ({questions.fields.length}/8)</h3>
      {questions.fields.map((question, index) => <article key={question.id} className="space-y-3 rounded-lg border bg-card p-4">
        <div className="flex items-center justify-between"><h4 className="font-medium">Câu {index + 1}</h4><div className="flex gap-1">
          <Button type="button" size="icon" variant="ghost" disabled={disabled || index === 0} onClick={() => questions.move(index, index - 1)} aria-label="Đưa lên"><ArrowUp className="size-4" /></Button>
          <Button type="button" size="icon" variant="ghost" disabled={disabled || index === questions.fields.length - 1} onClick={() => questions.move(index, index + 1)} aria-label="Đưa xuống"><ArrowDown className="size-4" /></Button>
          <Button type="button" size="icon" variant="ghost" disabled={disabled || questions.fields.length <= 5} onClick={() => questions.remove(index)} aria-label="Xóa câu"><Trash2 className="size-4" /></Button>
        </div></div>
        <Textarea aria-label={`Câu hỏi ${index + 1}`} {...form.register(`questions.${index}.questionText`)} disabled={disabled} />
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
      </article>)}
      <Button type="button" variant="outline" disabled={disabled || questions.fields.length >= 8} onClick={() => questions.append({ category: 'technical_depth', questionText: '', rationale: '', targetSkillOrGap: '', contextCitation: '', citationSource: 'cv', evaluationRubric: { poor: '', acceptable: '', excellent: '' }, orderIndex: questions.fields.length })}><Plus className="mr-2 size-4" />Thêm câu hỏi</Button>
    </section>
    <label className="block space-y-1 text-sm">Ghi chú hội đồng<Textarea {...form.register('notes')} disabled={disabled} /></label>
    {Object.keys(form.formState.errors).length > 0 && <p role="alert" className="text-sm text-destructive">Kiểm tra trường bắt buộc, tối thiểu 5 câu và tổng thời lượng agenda.</p>}
    {message && <p role="status" className="text-sm">{message}</p>}
    <Button type="submit" disabled={disabled || form.formState.isSubmitting}><Save className="mr-2 size-4" />{form.formState.isSubmitting ? 'Đang lưu…' : 'Lưu kế hoạch và câu hỏi'}</Button>
  </form>
}
