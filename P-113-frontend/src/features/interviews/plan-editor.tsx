import { useEffect, useState } from 'react'
import { type FieldErrors, useFieldArray, useForm, useWatch } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { AlertCircle, ArrowDown, ArrowUp, BookOpen, Plus, Save, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import CitationPickerDialog from '@/features/interviews/citation-picker-dialog'
import { QUESTION_DIFFICULTY_META } from '@/features/interviews/difficulty'
import { getErrorMessage } from '@/api/api-error'
import { interviewPlanSchema } from '@/lib/validation'
import { cn } from '@/lib/utils'
import type { InterviewContent, InterviewEnvelope, InterviewGroundingSources } from '@/types/interviews'

interface Props {
  content: InterviewContent
  version: number
  disabled: boolean
  groundingSources?: InterviewGroundingSources | null
  onSave: (content: InterviewContent, version: number) => Promise<InterviewEnvelope>
  onDirtyChange: (dirty: boolean) => void
}

function getArrayRootError(fieldError: unknown): string | undefined {
  if (!fieldError || typeof fieldError !== 'object') return undefined
  if ('message' in fieldError && typeof fieldError.message === 'string') return fieldError.message
  if ('root' in fieldError && fieldError.root && typeof fieldError.root === 'object' && 'message' in fieldError.root && typeof fieldError.root.message === 'string') {
    return fieldError.root.message
  }
  return undefined
}

function extractFirstValidationError(errors: FieldErrors<InterviewContent>): string {
  if (errors.durationMinutes?.message) return errors.durationMinutes.message
  const agendaRoot = getArrayRootError(errors.agenda)
  if (agendaRoot) return agendaRoot
  if (Array.isArray(errors.agenda)) {
    for (let i = 0; i < errors.agenda.length; i += 1) {
      const blockErr = errors.agenda[i]
      if (blockErr?.title?.message) return `Lịch trình phần ${i + 1}: ${blockErr.title.message}`
      if (blockErr?.durationMinutes?.message) return `Lịch trình phần ${i + 1}: ${blockErr.durationMinutes.message}`
    }
  }
  const questionsRoot = getArrayRootError(errors.questions)
  if (questionsRoot) return questionsRoot
  if (Array.isArray(errors.questions)) {
    for (let i = 0; i < errors.questions.length; i += 1) {
      const qErr = errors.questions[i]
      if (!qErr) continue
      const msg =
        qErr.questionText?.message ||
        qErr.targetSkillOrGap?.message ||
        qErr.rationale?.message ||
        qErr.citationSource?.message ||
        qErr.contextCitation?.message ||
        qErr.evaluationRubric?.poor?.message ||
        qErr.evaluationRubric?.acceptable?.message ||
        qErr.evaluationRubric?.excellent?.message
      if (msg) return `Câu ${i + 1}: ${msg}`
    }
  }
  if (errors.notes?.message) return errors.notes.message
  return 'Vui lòng kiểm tra các trường bắt buộc, trích dẫn căn cứ (CV/JD) và tổng thời lượng lịch trình.'
}

function toFormValues(content: InterviewContent): InterviewContent {
  return {
    durationMinutes: content.durationMinutes,
    agenda: content.agenda,
    notes: content.notes ?? '',
    questions: content.questions.map((q) => ({
      ...q,
      difficulty: q.difficulty ?? null,
      contextCitation: q.contextCitation ?? '',
    })),
  }
}

export default function PlanEditor({ content, version, disabled, groundingSources, onSave, onDirtyChange }: Props) {
  const [baseVersion, setBaseVersion] = useState(version)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [confirmDiscard, setConfirmDiscard] = useState(false)
  const [pickerState, setPickerState] = useState<{ index: number; source: 'cv' | 'jd' } | null>(null)
  const [agendaOpen, setAgendaOpen] = useState(false)
  const [expandedDetails, setExpandedDetails] = useState<Record<string, boolean>>({})
  const form = useForm<InterviewContent>({ resolver: zodResolver(interviewPlanSchema), defaultValues: toFormValues(content) })
  const questions = useFieldArray({ control: form.control, name: 'questions' })
  const agenda = useFieldArray({ control: form.control, name: 'agenda' })
  const watchedQuestions = useWatch({ control: form.control, name: 'questions' })
  const watchedAgenda = useWatch({ control: form.control, name: 'agenda' })
  const watchedDuration = useWatch({ control: form.control, name: 'durationMinutes' })
  const agendaSum = (watchedAgenda ?? []).reduce((sum, item) => sum + (Number(item?.durationMinutes) || 0), 0)
  const targetDuration = Number(watchedDuration) || 0
  const durationDelta = targetDuration - agendaSum
  const isDirty = form.formState.isDirty
  useEffect(() => { onDirtyChange(isDirty) }, [isDirty, onDirtyChange])
  useEffect(() => () => onDirtyChange(false), [onDirtyChange])
  function discardChanges() {
    form.reset(toFormValues(content))
    setBaseVersion(version)
    setErrorMessage(null)
  }
  async function submit(values: InterviewContent) {
    setErrorMessage(null)
    try {
      const normalizedQuestions = values.questions.map((q, i) => {
        const trimmedCitation = (q.contextCitation ?? '').trim()
        return {
          ...q,
          difficulty: q.category === 'compensation_expectation' ? null : (q.difficulty || null),
          contextCitation: q.citationSource === 'none' ? null : trimmedCitation || null,
          orderIndex: i,
        }
      })
      const response = await onSave({ ...values, questions: normalizedQuestions }, baseVersion)
      if (response.activePlan) form.reset(toFormValues(response.activePlan))
      setBaseVersion(response.activeVersion)
    } catch (error) {
      const message = getErrorMessage(error, 'Không lưu được. Bản đang sửa được giữ lại; hãy tải bản mới trước khi tiếp tục.')
      setErrorMessage(message)
      toast.error(message)
    }
  }
  function onInvalid(errors: FieldErrors<InterviewContent>) {
    const message = extractFirstValidationError(errors)
    setErrorMessage(message)
    toast.error(message)
  }
  function syncTotalToAgendaSum() {
    if (agendaSum < 15 || agendaSum > 180) return
    form.setValue('durationMinutes', agendaSum, { shouldDirty: true, shouldValidate: true })
  }
  function balanceLongestAgendaBlock() {
    const blocks = form.getValues('agenda')
    if (blocks.length === 0 || durationDelta === 0) return
    let longestIndex = 0
    for (let i = 1; i < blocks.length; i += 1) {
      if ((Number(blocks[i]?.durationMinutes) || 0) > (Number(blocks[longestIndex]?.durationMinutes) || 0)) {
        longestIndex = i
      }
    }
    const updatedMinutes = (Number(blocks[longestIndex]?.durationMinutes) || 0) + durationDelta
    if (updatedMinutes < 1) return
    form.setValue(`agenda.${longestIndex}.durationMinutes`, updatedMinutes, { shouldDirty: true, shouldValidate: true })
  }
  const agendaRootError = getArrayRootError(form.formState.errors.agenda)
  const questionsRootError = getArrayRootError(form.formState.errors.questions)
  return <form onSubmit={form.handleSubmit(submit, onInvalid)} className="space-y-5">
    <div className="flex flex-wrap items-center gap-3">
      <Label htmlFor="interview-duration">Thời lượng (phút)</Label>
      <Input id="interview-duration" type="number" className="w-24" {...form.register('durationMinutes')} disabled={disabled} />
      <span className={cn('text-xs', durationDelta === 0 ? 'text-muted-foreground' : 'font-medium text-amber-700 dark:text-amber-400')}>
        Tổng lịch trình: {agendaSum}/{targetDuration} phút{durationDelta !== 0 ? ` (lệch ${durationDelta > 0 ? `-${durationDelta}` : `+${Math.abs(durationDelta)}`}p)` : ''}
      </span>
      <span className="text-sm text-muted-foreground" role="status">· {isDirty ? 'Có thay đổi chưa lưu' : baseVersion !== version ? 'Có phiên bản mới' : 'Đã lưu'}</span>
      {(isDirty || baseVersion !== version) && <Button type="button" variant="outline" className="ml-auto" onClick={() => isDirty ? setConfirmDiscard(true) : discardChanges()}>{baseVersion !== version ? 'Tải phiên bản mới' : 'Hủy thay đổi'}</Button>}
    </div>
    {durationDelta !== 0 && !disabled && (
      <div className="flex flex-wrap items-center gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs">
        <span className="text-amber-800 dark:text-amber-300">
          Tổng số phút các phần lịch trình ({agendaSum}p) chưa bằng thời lượng phỏng vấn ({targetDuration}p):
        </span>
        {agendaSum >= 15 && agendaSum <= 180 && (
          <Button type="button" size="sm" variant="outline" className="h-7 text-xs" onClick={syncTotalToAgendaSum}>
            Đặt tổng thời lượng = {agendaSum} phút
          </Button>
        )}
        {targetDuration >= 15 && targetDuration <= 180 && (
          <Button type="button" size="sm" variant="outline" className="h-7 text-xs" onClick={balanceLongestAgendaBlock}>
             Tự bù vào phần chính ({targetDuration} phút)
          </Button>
        )}
      </div>
    )}
    {form.formState.errors.durationMinutes?.message && <p role="alert" className="text-xs text-destructive">{form.formState.errors.durationMinutes.message}</p>}
    <AlertDialog open={confirmDiscard} onOpenChange={setConfirmDiscard}>
      <AlertDialogContent>
        <AlertDialogHeader><AlertDialogTitle>Hủy các thay đổi chưa lưu?</AlertDialogTitle><AlertDialogDescription>Các chỉnh sửa chưa lưu sẽ bị bỏ và kế hoạch sẽ trở về phiên bản đã lưu. Bạn không thể khôi phục các chỉnh sửa này.</AlertDialogDescription></AlertDialogHeader>
        <AlertDialogFooter><AlertDialogCancel>Tiếp tục chỉnh sửa</AlertDialogCancel><AlertDialogAction onClick={() => { discardChanges(); toast.success('Đã hủy các thay đổi chưa lưu.') }}>Xác nhận hủy thay đổi</AlertDialogAction></AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
    <details
      className="space-y-2 rounded-lg border p-4"
      open={agendaOpen || durationDelta !== 0 || Boolean(form.formState.errors.agenda)}
      onToggle={(event) => setAgendaOpen(event.currentTarget.open)}
    >
      <summary className="cursor-pointer font-semibold">
        Lịch trình buổi phỏng vấn ({agendaSum} phút)
      </summary>
      {agenda.fields.map((block, index) => {
        const blockError = Array.isArray(form.formState.errors.agenda) ? form.formState.errors.agenda[index] : undefined
        return <div key={block.id} className="space-y-1">
          <div className="flex gap-2">
            <Input aria-label={`Nội dung phần ${index + 1}`} {...form.register(`agenda.${index}.title`)} disabled={disabled} />
            <Input aria-label={`Số phút phần ${index + 1}`} className="w-24" type="number" {...form.register(`agenda.${index}.durationMinutes`)} disabled={disabled} />
            <Button type="button" variant="ghost" disabled={disabled || agenda.fields.length < 2} onClick={() => agenda.remove(index)} aria-label="Xóa phần"><Trash2 className="size-4" /></Button>
          </div>
          {(blockError?.title?.message || blockError?.durationMinutes?.message) && (
            <p role="alert" className="text-xs text-destructive">{blockError.title?.message || blockError.durationMinutes?.message}</p>
          )}
        </div>
      })}
      {agendaRootError && <p role="alert" className="text-xs text-destructive">{agendaRootError}</p>}
      <Button type="button" size="sm" variant="outline" disabled={disabled} onClick={() => agenda.append({ title: '', durationMinutes: 5 })}><Plus className="mr-2 size-4" />Thêm phần</Button>
    </details>
    <section className="space-y-3">
      <h3 className="font-semibold">Câu hỏi cá nhân hóa ({questions.fields.length}/8)</h3>
      <p className="text-sm text-muted-foreground">Dùng mũi tên để sắp xếp thứ tự câu hỏi khi xuất PDF.</p>
      {questionsRootError && <p role="alert" className="text-xs text-destructive">{questionsRootError}</p>}
      {questions.fields.map((question, index) => {
        const questionError = Array.isArray(form.formState.errors.questions) ? form.formState.errors.questions[index] : undefined
        const currentQuestion = watchedQuestions?.[index]
        const currentCategory = currentQuestion?.category ?? question.category
        const currentSource = currentQuestion?.citationSource ?? question.citationSource
        const currentDifficulty = currentCategory === 'compensation_expectation' ? null : (currentQuestion?.difficulty ?? question.difficulty ?? null)
        const difficultyBadge = currentDifficulty ? QUESTION_DIFFICULTY_META[currentDifficulty] : null
        const hasDetailError = Boolean(
          questionError?.targetSkillOrGap ||
          questionError?.category ||
          questionError?.difficulty ||
          questionError?.rationale ||
          questionError?.contextCitation ||
          questionError?.citationSource ||
          questionError?.evaluationRubric
        )
        const isDetailsOpen = hasDetailError || Boolean(expandedDetails[question.id])
        const categoryReg = form.register(`questions.${index}.category`)
        const sourceReg = form.register(`questions.${index}.citationSource`)
        return <article key={question.id} className={cn('space-y-3 rounded-lg border bg-card p-4', questionError && 'border-destructive/60')}>
          <div className="flex items-center justify-between"><div className="flex items-center gap-2"><h4 className="font-medium">Câu {index + 1}</h4>{difficultyBadge && <Badge variant="outline" className={difficultyBadge.className}>{difficultyBadge.label}</Badge>}</div><div className="flex gap-1">
            <Button type="button" size="icon" variant="ghost" disabled={disabled || index === 0} onClick={() => questions.move(index, index - 1)} aria-label={`Đưa câu ${index + 1} lên`} title="Đưa câu hỏi lên"><ArrowUp className="size-4" /></Button>
            <Button type="button" size="icon" variant="ghost" disabled={disabled || index === questions.fields.length - 1} onClick={() => questions.move(index, index + 1)} aria-label={`Đưa câu ${index + 1} xuống`} title="Đưa câu hỏi xuống"><ArrowDown className="size-4" /></Button>
            <Button type="button" size="icon" variant="ghost" disabled={disabled || questions.fields.length <= 5} onClick={() => questions.remove(index)} aria-label="Xóa câu"><Trash2 className="size-4" /></Button>
          </div></div>
          <label className="block space-y-1 text-sm font-medium">Câu hỏi<Textarea aria-label={`Câu hỏi ${index + 1}`} {...form.register(`questions.${index}.questionText`)} disabled={disabled} /></label>
          {questionError?.questionText?.message && <p role="alert" className="text-xs text-destructive">{questionError.questionText.message}</p>}
          <details
            className="rounded-md bg-muted/40 p-3"
            open={isDetailsOpen}
            onToggle={(event) => {
              const nextOpen = event.currentTarget.open
              setExpandedDetails((prev) => (prev[question.id] === nextOpen ? prev : { ...prev, [question.id]: nextOpen }))
            }}
          >
            <summary className="cursor-pointer text-sm font-medium">Chi tiết và tiêu chí đánh giá</summary>
            <div className="mt-3 space-y-3">
          <div className="grid gap-3 md:grid-cols-3">
            <div className="space-y-1">
              <label className="block space-y-1 text-sm">Trọng tâm<Input {...form.register(`questions.${index}.targetSkillOrGap`)} disabled={disabled} /></label>
              {questionError?.targetSkillOrGap?.message && <p role="alert" className="text-xs text-destructive">{questionError.targetSkillOrGap.message}</p>}
            </div>
            <label className="space-y-1 text-sm">Loại câu hỏi<select
              className="h-9 w-full rounded-md border bg-background px-2"
              {...categoryReg}
              onChange={(event) => {
                void categoryReg.onChange(event)
                const nextCategory = event.target.value
                const currentCitation = (form.getValues(`questions.${index}.contextCitation`) ?? '').trim()
                if ((nextCategory === 'open_ended' || nextCategory === 'compensation_expectation') && !currentCitation) {
                  form.setValue(`questions.${index}.citationSource`, 'none', { shouldDirty: true, shouldValidate: true })
                }
                if (nextCategory === 'compensation_expectation') {
                  form.setValue(`questions.${index}.difficulty`, null, { shouldDirty: true, shouldValidate: true })
                }
              }}
              disabled={disabled}
            >
              <option value="technical_depth">Đào sâu kỹ thuật</option>
              <option value="missing_skill">Kiểm chứng kỹ năng</option>
              <option value="project_probe">Dự án</option>
              <option value="timeline_verification">Làm rõ timeline</option>
              <option value="document_clarification">Làm rõ chứng từ</option>
              <option value="compensation_expectation">Kỳ vọng đãi ngộ</option>
              <option value="open_ended">Câu hỏi mở (HR tự thêm)</option>
            </select></label>
            <label className="space-y-1 text-sm">Độ khó<select
              className="h-9 w-full rounded-md border bg-background px-2 disabled:opacity-60"
              value={currentDifficulty ?? ''}
              onChange={(event) => {
                const next = event.target.value
                form.setValue(
                  `questions.${index}.difficulty`,
                  next === 'easy' || next === 'medium' || next === 'hard' ? next : null,
                  { shouldDirty: true, shouldValidate: true },
                )
              }}
              disabled={disabled || currentCategory === 'compensation_expectation'}
            >
              <option value="">{currentCategory === 'compensation_expectation' ? 'Không áp dụng' : 'Chưa gắn'}</option>
              <option value="easy">Dễ</option>
              <option value="medium">Vừa</option>
              <option value="hard">Khó</option>
            </select></label>
          </div>
          <div className="space-y-1">
            <label className="block space-y-1 text-sm">Lý do hỏi<Textarea {...form.register(`questions.${index}.rationale`)} disabled={disabled} /></label>
            {questionError?.rationale?.message && <p role="alert" className="text-xs text-destructive">{questionError.rationale.message}</p>}
          </div>
          <div className="space-y-2 rounded-md border bg-background/40 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="flex flex-wrap items-center gap-2 text-sm">
                <span>Nguồn căn cứ</span>
                <select
                  className="rounded-md border bg-background px-2 py-1"
                  {...sourceReg}
                  onChange={(event) => {
                    void sourceReg.onChange(event)
                    if (event.target.value === 'none') {
                      form.setValue(`questions.${index}.contextCitation`, '', { shouldDirty: true, shouldValidate: true })
                    }
                  }}
                  disabled={disabled}
                >
                  <option value="none">Không cần trích dẫn (câu hỏi mở / đãi ngộ)</option>
                  <option value="cv">CV ứng viên</option>
                  <option value="jd">JD vị trí</option>
                </select>
              </label>
              {currentSource !== 'none' && groundingSources && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={disabled}
                  onClick={() => setPickerState({ index, source: currentSource === 'jd' ? 'jd' : 'cv' })}
                >
                  <BookOpen className="mr-1.5 size-3.5" />Chọn trích dẫn từ CV / JD
                </Button>
              )}
            </div>
            {questionError?.citationSource?.message && <p role="alert" className="text-xs text-destructive">{questionError.citationSource.message}</p>}
            {currentSource === 'none' ? (
              <p className="text-xs text-muted-foreground">Câu hỏi này không yêu cầu trích dẫn CV/JD. Đổi nguồn sang CV hoặc JD nếu bạn muốn gắn căn cứ từ hồ sơ.</p>
            ) : (
              <div className="space-y-1">
                <label className="block space-y-1 text-sm">
                  Câu trích dẫn căn cứ
                  <Textarea
                    placeholder={`Bấm "Chọn trích dẫn từ CV / JD" hoặc dán đoạn nguyên văn từ ${currentSource.toUpperCase()}…`}
                    {...form.register(`questions.${index}.contextCitation`)}
                    disabled={disabled}
                  />
                </label>
                <p className="text-xs text-muted-foreground">Cần khớp nguyên văn với {currentSource.toUpperCase()}. Dùng nút &ldquo;Chọn trích dẫn từ CV / JD&rdquo; để chèn nhanh không cần gõ tay.</p>
                {questionError?.contextCitation?.message && <p role="alert" className="text-xs text-destructive">{questionError.contextCitation.message}</p>}
              </div>
            )}
          </div>
          <div className="grid gap-3 md:grid-cols-3">{(['poor', 'acceptable', 'excellent'] as const).map((level, i) => <div key={level} className="space-y-1"><label className="block space-y-1 text-sm">{['Chưa đạt', 'Đạt', 'Tốt'][i]}<Textarea {...form.register(`questions.${index}.evaluationRubric.${level}`)} disabled={disabled} /></label>{questionError?.evaluationRubric?.[level]?.message && <p role="alert" className="text-xs text-destructive">{questionError.evaluationRubric[level]?.message}</p>}</div>)}</div>
            </div>
          </details>
        </article>
      })}
      <Button
        type="button"
        variant="outline"
        disabled={disabled || questions.fields.length >= 8}
        onClick={() =>
          questions.append({
            category: 'open_ended',
            difficulty: null,
            questionText: '',
            rationale: 'Câu hỏi mở do HR bổ sung để tìm hiểu thêm về sự phù hợp và định hướng công việc.',
            targetSkillOrGap: 'Đánh giá chung & mức độ phù hợp',
            contextCitation: '',
            citationSource: 'none',
            evaluationRubric: {
              poor: 'Trả lời chung chung, thiếu định hướng rõ ràng hoặc chưa nắm yêu cầu công việc.',
              acceptable: 'Nêu được quan điểm rõ ràng, phù hợp với môi trường và yêu cầu cơ bản của vị trí.',
              excellent: 'Trả lời mạch lạc, chủ động, có ví dụ thực tế và thể hiện sự phù hợp cao với đội ngũ.',
            },
            orderIndex: questions.fields.length,
          })
        }
      >
        <Plus className="mr-2 size-4" />Thêm câu hỏi mở (đã điền sẵn mẫu tiêu chí)
      </Button>
    </section>
    <div className="space-y-1">
      <label className="block space-y-1 text-sm">Ghi chú hội đồng<Textarea {...form.register('notes')} disabled={disabled} /></label>
      {form.formState.errors.notes?.message && <p role="alert" className="text-xs text-destructive">{form.formState.errors.notes.message}</p>}
    </div>
    {errorMessage && (
      <Alert variant="destructive" className="border-destructive/50 bg-destructive/10">
        <AlertCircle className="size-4" />
        <AlertTitle>Không thể lưu thay đổi</AlertTitle>
        <AlertDescription>{errorMessage}</AlertDescription>
      </Alert>
    )}
    <div className="sticky bottom-0 z-10 flex flex-wrap items-center justify-end gap-3 border-t bg-card py-3"><span className="mr-auto text-sm text-muted-foreground">{isDirty ? 'Có thay đổi chưa lưu' : 'Đã lưu'}</span><Button type="submit" disabled={disabled || !isDirty || form.formState.isSubmitting}><Save className="mr-2 size-4" />{form.formState.isSubmitting ? 'Đang lưu…' : 'Lưu thay đổi'}</Button></div>
    {pickerState && groundingSources && (
      <CitationPickerDialog
        key={`${pickerState.index}:${pickerState.source}`}
        open
        onOpenChange={(open) => { if (!open) setPickerState(null) }}
        initialSource={pickerState.source}
        sources={groundingSources}
        onSelect={(quote, source) => {
          form.setValue(`questions.${pickerState.index}.citationSource`, source, { shouldDirty: true, shouldValidate: true })
          form.setValue(`questions.${pickerState.index}.contextCitation`, quote, { shouldDirty: true, shouldValidate: true })
        }}
      />
    )}
  </form>
}
