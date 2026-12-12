import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertTriangle, Download, EyeOff, FileText, Mail, Phone, RefreshCw, Unlock, X } from 'lucide-react'
import { toast } from 'sonner'

const EmailDraftModal = lazy(() => import('@/features/interviews/email-draft-modal'))
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import ErrorState from '@/components/error-state'
import CitationPickerDialog from '@/features/interviews/citation-picker-dialog'
import PlanEditor from '@/features/interviews/plan-editor'
import CompensationPanel from '@/features/interviews/compensation-panel'
import ManagerPreferenceForm from '@/features/interviews/manager-preference-form'
import { exportInterview, getSavedInterviewCompensations, revealInterviewContact } from '@/api/interviews'
import { getErrorMessage } from '@/api/api-error'
import { useCampaign } from '@/hooks/use-campaigns'
import { useInterviewActions, useInterviewPlan } from '@/hooks/use-interviews'
import { cn } from '@/lib/utils'
import {
  formatInterviewJobError,
  PLAN_DIFFICULTY_OPTIONS,
  QUESTION_CATEGORY_LABELS,
  QUESTION_DIFFICULTY_META,
} from '@/features/interviews/difficulty'
import type { InterviewContent, PlanDifficultyMode } from '@/types/interviews'
import { useInterviewGenerationQueue } from '@/contexts/interview-generation-queue-context'

interface Props { campaignId: string; screeningId: string; maskedCode: string; isDirty: boolean; onDirtyChange: (dirty: boolean) => void }

export default function InterviewWorkspace({ campaignId, screeningId, maskedCode, isDirty, onDirtyChange }: Props) {
  const plan = useInterviewPlan(campaignId, screeningId)
  const campaign = useCampaign(campaignId)
  const actions = useInterviewActions(campaignId, screeningId)
  const generationQueue = useInterviewGenerationQueue()
  const [includePii, setIncludePii] = useState(false)
  const [calculationId, setCalculationId] = useState<string>()
  const [includeCalculation, setIncludeCalculation] = useState(false)
  const [editorEpoch, setEditorEpoch] = useState(0)
  const [emailModalOpen, setEmailModalOpen] = useState(false)
  const [draftDialogOpen, setDraftDialogOpen] = useState(false)
  const [dismissedDraftId, setDismissedDraftId] = useState<string | null>(null)
  const [sourceViewerOpen, setSourceViewerOpen] = useState(false)
  const [generateDialogOpen, setGenerateDialogOpen] = useState(false)
  const [difficulty, setDifficulty] = useState<PlanDifficultyMode>('progressive')
  const [sessionJobId, setSessionJobId] = useState<string | null>(null)
  const [dismissedErrorJobId, setDismissedErrorJobId] = useState<string | null>(null)
  const observedJobs = useRef(new Set<string>())
  const savedCompensations = useQuery({
    queryKey: ['interviews', campaignId, screeningId, 'compensation-history'] as const,
    queryFn: () => getSavedInterviewCompensations(campaignId, screeningId),
    enabled: Boolean(campaignId && screeningId),
    staleTime: 60_000,
    retry: false,
  })
  const effectiveCalculationId = calculationId ?? savedCompensations.data?.items[0]?.savedCalculationId
  const reveal = useMutation({ mutationFn: () => revealInterviewContact(campaignId, screeningId) })
  const exporter = useMutation({ mutationFn: ({ format, questionsOnly = false }: { format: 'md' | 'pdf'; questionsOnly?: boolean }) => exportInterview(campaignId, screeningId, {
    format, expectedVersion: plan.data?.activeVersion ?? 0, questionsOnly,
    includePii: questionsOnly ? false : includePii,
    calculationId: questionsOnly ? undefined : includeCalculation ? effectiveCalculationId : undefined,
  }), onSuccess: () => toast.success('Đã bắt đầu tải tài liệu.'), onError: (error) => toast.error(getErrorMessage(error, 'Không xuất được tài liệu.')) })
  const version = plan.data?.activeVersion ?? 0
  const archived = campaign.data?.status === 'archived'
  const busy = actions.generate.isPending || actions.activate.isPending || actions.save.isPending
  const actionError = actions.activate.error || exporter.error || reveal.error
  const resetReveal = reveal.reset
  useEffect(() => {
    const job = plan.data?.job
    if (!job || actions.generate.isPending || (job.state !== 'pending' && job.state !== 'running')) return
    if (generationQueue.jobs.some((tracked) => tracked.serverJobId === job.id || (tracked.campaignId === campaignId && tracked.screeningId === screeningId && !tracked.serverJobId && (tracked.status === 'pending' || tracked.status === 'running')))) {
      observedJobs.current.add(job.id)
      return
    }
    if (observedJobs.current.has(job.id)) return
    observedJobs.current.add(job.id)
    generationQueue.track({ campaignId, screeningId, serverJobId: job.id, maskedCode: plan.data?.maskedCode || maskedCode, attempts: job.attempts, status: job.state, progressPercent: job.state === 'pending' ? 25 : 65, errorMessage: null })
  }, [actions.generate.isPending, campaignId, generationQueue, maskedCode, plan.data, screeningId])
  useEffect(() => {
    if (plan.isError) resetReveal()
    return () => resetReveal()
  }, [plan.isError, resetReveal])

  async function save(content: InterviewContent, baseVersion: number) {
    const result = await actions.save.mutateAsync({ content, version: baseVersion })
    toast.success('Đã lưu kế hoạch phỏng vấn.')
    return result
  }
  async function triggerGeneration(selectedDifficulty: PlanDifficultyMode) {
    if (!plan.data) return
    const mode = plan.data.activePlan ? 'regenerate' : plan.data.job?.state === 'failed' ? 'retry' : 'initial'
    const id = generationQueue.track({ campaignId, screeningId, maskedCode: plan.data.maskedCode ?? maskedCode, status: 'pending', progressPercent: 10 })
    setGenerateDialogOpen(false)
    try {
      const result = await actions.generate.mutateAsync({ mode, version, difficulty: selectedDifficulty })
      const job = result.job
      if (job?.id) {
        setSessionJobId(job.id)
        setDismissedErrorJobId(null)
      }
      const status = job?.state === 'succeeded' ? 'ready' : job?.state
      if (status === 'pending' || status === 'running' || status === 'ready' || status === 'failed' || status === 'cancelled') {
        generationQueue.update(id, { serverJobId: job?.id, attempts: job?.attempts, status, progressPercent: status === 'pending' ? 25 : status === 'running' ? 65 : status === 'ready' ? 100 : 10, errorMessage: status === 'failed' ? formatInterviewJobError(job?.errorCode) : null })
      } else {
        generationQueue.update(id, { status: 'failed', errorMessage: 'Không nhận được trạng thái tác vụ từ máy chủ.' })
      }
    } catch (error) {
      generationQueue.update(id, { status: 'failed', errorMessage: getErrorMessage(error) })
    }
  }
  if (plan.isLoading) return <Skeleton className="h-80 w-full" />
  if (plan.isError) return <ErrorState message={getErrorMessage(plan.error, 'Không truy cập được vòng phỏng vấn.')} onRetry={() => void plan.refetch()} />
  const data = plan.data
  if (!data) return null
  const statusLabel: Record<string, string> = { not_generated: 'Chưa tạo kế hoạch', pending: 'Chờ tạo kế hoạch', running: 'Đang tạo câu hỏi…', failed: 'Tạo chưa thành công', ready: 'Sẵn sàng phỏng vấn', ready_with_draft: 'Có bản nháp mới', cancelled: 'Tác vụ đã dừng' }
  const statusDotClass: Record<string, string> = {
    ready: 'bg-emerald-500',
    ready_with_draft: 'bg-sky-500',
    running: 'animate-pulse bg-amber-500',
    pending: 'animate-pulse bg-amber-500',
    failed: 'bg-rose-500',
    not_generated: 'bg-muted-foreground/50',
    cancelled: 'bg-muted-foreground/50',
  }
  const summary = data.screeningSummary
  const focusGaps = summary ? (summary.priorityGaps.length > 0 ? summary.priorityGaps : summary.missingSkills) : []
  const isDraftDismissed = Boolean(data.draft && dismissedDraftId === data.draft.revisionId)
  const showInlineFailureBanner = Boolean(
    data.job?.state === 'failed' && (!data.activePlan || (sessionJobId === data.job.id && dismissedErrorJobId !== data.job.id)),
  )
  const isGenerating = data.job?.state === 'pending' || data.job?.state === 'running'
  return <div className="space-y-4 rounded-lg border bg-card p-4 md:p-6">
    <header className="flex flex-col gap-3 border-b pb-4 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-xl font-semibold tracking-tight">
            {reveal.data ? (
              <>
                {reveal.data.fullName}{' '}
                <span className="text-sm font-normal text-muted-foreground">({data.maskedCode ?? maskedCode})</span>
              </>
            ) : (
              data.maskedCode ?? maskedCode
            )}
          </h2>
          {data.draft ? (
            <button
              type="button"
              onClick={() => setDraftDialogOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-full border border-sky-500/40 bg-sky-500/10 px-2.5 py-0.5 text-xs font-medium text-sky-700 transition-colors hover:bg-sky-500/20 dark:text-sky-300"
              title="Bấm để xem và áp dụng bản nháp mới"
            >
              <span className="size-1.5 rounded-full bg-sky-500" />
              Có bản nháp #{data.draft.revisionNumber} · Xem
            </button>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full border bg-muted/50 px-2.5 py-0.5 text-xs font-medium text-foreground">
              <span className={cn('size-1.5 rounded-full', statusDotClass[data.state] ?? 'bg-muted-foreground')} />
              {statusLabel[data.state] ?? data.state}
            </span>
          )}
          {archived && <Badge variant="outline">Đợt đã lưu trữ</Badge>}
        </div>
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-muted-foreground">
          {summary?.jobTitle && <span>Vị trí: <strong className="font-medium text-foreground">{summary.jobTitle}</strong></span>}
          {summary?.overallScore != null && (
            <>
              <span>·</span>
              <span>Điểm vòng 1: <strong className="font-medium text-foreground">{summary.overallScore}</strong></span>
            </>
          )}
          {summary?.rank != null && (
            <>
              <span>·</span>
              <span>Hạng <strong className="font-medium text-foreground">#{summary.rank}</strong></span>
            </>
          )}
        </div>
      </div>

      <div className="flex shrink-0 flex-wrap items-center gap-2 sm:justify-end">
        {(Boolean(data.activePlan) || !showInlineFailureBanner) && (
          <Button
            variant={data.activePlan ? 'outline' : 'default'}
            size="sm"
            disabled={archived || busy || isGenerating}
            onClick={() => setGenerateDialogOpen(true)}
          >
            {isGenerating
              ? 'Đang tạo câu hỏi…'
              : data.activePlan
                ? 'Sinh lại bản nháp'
                : data.job?.state === 'failed'
                  ? 'Thử tạo lại'
                  : 'Tạo kế hoạch'}
          </Button>
        )}
        {data.activePlan && (
          <Dialog>
            <DialogTrigger asChild>
              <Button variant="outline" size="sm" disabled={data.sourceChanged || busy || exporter.isPending}>
                <Download className="mr-1.5 size-4" />Xuất
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader><DialogTitle>Xuất tài liệu phỏng vấn</DialogTitle></DialogHeader>
              {isDirty && <p role="alert" className="text-sm text-amber-700">Có thay đổi chưa lưu. Hãy đóng cửa sổ và lưu thay đổi trước khi xuất, hoặc xuất phiên bản đã lưu.</p>}
              <Button variant="outline" onClick={() => exporter.mutate({ format: 'pdf', questionsOnly: true })} disabled={exporter.isPending}>Xuất câu hỏi (PDF){isDirty ? ' · bản đã lưu' : ''}</Button>
              <details className="space-y-3 rounded-md border p-3"><summary className="cursor-pointer text-sm font-medium">Phiếu cho hội đồng</summary><div className="mt-3 space-y-3"><label className="flex items-center gap-2 text-sm"><Checkbox checked={includePii} onCheckedChange={(checked) => setIncludePii(checked === true)} />Kèm thông tin liên hệ</label><label className="flex items-center gap-2 text-sm"><Checkbox checked={includeCalculation && Boolean(effectiveCalculationId)} disabled={!effectiveCalculationId} onCheckedChange={(checked) => setIncludeCalculation(checked === true)} />Kèm bản tính đãi ngộ đã lưu{!effectiveCalculationId ? ' (chưa lưu bản tính)' : ''}</label><div className="flex gap-2">{(['md', 'pdf'] as const).map((format) => <Button key={format} variant="outline" disabled={exporter.isPending} onClick={() => exporter.mutate({ format })}>Xuất {format === 'md' ? 'Markdown' : 'PDF'}{isDirty ? ' · bản đã lưu' : ''}</Button>)}</div></div></details>
            </DialogContent>
          </Dialog>
        )}
        <Button
          size="sm"
          disabled={archived}
          onMouseEnter={() => { void import('@/features/interviews/email-draft-modal') }}
          onClick={() => setEmailModalOpen(true)}
        >
          <Mail className="mr-1.5 size-4" />Soạn email mời
        </Button>
      </div>
    </header>

    <section className="rounded-lg border bg-muted/25 px-3.5 py-2.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0 flex-1 space-y-1.5">
          {reveal.data ? (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
              <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
                <Mail className="size-3.5 text-muted-foreground" />
                {reveal.data.email}
              </span>
              <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                <Phone className="size-3.5" />
                {reveal.data.phone ?? 'Chưa có số điện thoại'}
              </span>
              <span className="text-[11px] text-muted-foreground">· Đã ghi nhận mở thông tin liên hệ</span>
            </div>
          ) : null}

          {summary && (summary.matchedSkills.length > 0 || focusGaps.length > 0) ? (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
              {summary.matchedSkills.length > 0 && (
                <div className="flex flex-wrap items-center gap-1">
                  <span className="font-medium text-muted-foreground">Đạt từ CV:</span>
                  {summary.matchedSkills.slice(0, 5).map((skill) => (
                    <Badge key={skill} variant="outline" className="border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0 text-[11px] font-normal text-emerald-700 dark:text-emerald-300">
                      {skill}
                    </Badge>
                  ))}
                </div>
              )}
              {focusGaps.length > 0 && (
                <div className="flex flex-wrap items-center gap-1">
                  <span className="font-medium text-muted-foreground">Cần kiểm chứng:</span>
                  {focusGaps.map((gap) => (
                    <Badge key={gap} variant="outline" className="border-amber-500/40 bg-amber-500/10 px-1.5 py-0 text-[11px] font-normal text-amber-700 dark:text-amber-300">
                      {gap}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          ) : !reveal.data ? (
            <p className="text-muted-foreground">Hồ sơ đang ở chế độ ẩn danh · Việc mở thông tin liên hệ sẽ được ghi nhận bảo mật.</p>
          ) : null}

          {summary && summary.warnings.length > 0 && (
            <p className="flex items-start gap-1.5 text-amber-700 dark:text-amber-400">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
              <span>Lưu ý hồ sơ: {summary.warnings.join(' · ')}</span>
            </p>
          )}
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          {data.groundingSources && (
            <Button type="button" variant="outline" size="sm" className="h-8 px-2.5 text-xs" onClick={() => setSourceViewerOpen(true)}>
              <FileText className="mr-1.5 size-3.5" />Xem CV / JD
            </Button>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-8 px-2.5 text-xs"
            disabled={reveal.isPending}
            title="Việc mở thông tin liên hệ được ghi nhận nhật ký bảo mật"
            onClick={() => (reveal.data ? reveal.reset() : reveal.mutate())}
          >
            {reveal.data ? <EyeOff className="mr-1.5 size-3.5" /> : <Unlock className="mr-1.5 size-3.5" />}
            {reveal.isPending ? 'Đang mở…' : reveal.data ? 'Ẩn liên hệ' : 'Mở liên hệ'}
          </Button>
        </div>
      </div>
    </section>

    {data.sourceChanged && <p role="alert" className="rounded-md border border-amber-500/40 bg-amber-500/10 p-3 text-sm">Nguồn CV/JD hoặc lần duyệt của ứng viên đã thay đổi. Hãy sinh và duyệt bản nháp mới (hoặc lưu lại kế hoạch) trước khi xuất phiếu.</p>}
    {showInlineFailureBanner && data.job && (
      <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
        <span>{formatInterviewJobError(data.job.errorCode)}</span>
        <div className="flex items-center gap-2">
          {data.activePlan && (
            <Button type="button" size="sm" variant="ghost" onClick={() => setDismissedErrorJobId(data.job!.id)}>
              Ẩn thông báo
            </Button>
          )}
          {!archived && (
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => setGenerateDialogOpen(true)}>
              <RefreshCw className="mr-1.5 size-3.5" />{data.activePlan ? 'Sinh lại bản nháp' : 'Thử tạo lại'}
            </Button>
          )}
        </div>
      </div>
    )}
    {actionError && <p role="alert" className="text-sm text-destructive">{getErrorMessage(actionError, 'Không thực hiện được thao tác.')}</p>}
    {data.draft && <Dialog open={draftDialogOpen} onOpenChange={setDraftDialogOpen}>
      {!isDraftDismissed && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-sky-500/30 bg-sky-500/10 px-3.5 py-2.5">
          <p className="text-sm">Đã tạo xong <strong>Bản nháp #{data.draft.revisionNumber}</strong>. Kế hoạch hiện tại vẫn đang được giữ nguyên.</p>
          <div className="flex items-center gap-1.5">
            <DialogTrigger asChild><Button size="sm" className="h-8 text-xs">Xem & áp dụng</Button></DialogTrigger>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="size-8 text-muted-foreground hover:text-foreground"
              title="Tạm ẩn thông báo (vẫn mở lại được từ nhãn Có bản nháp trên tiêu đề)"
              onClick={() => setDismissedDraftId(data.draft!.revisionId)}
            >
              <X className="size-4" />
            </Button>
          </div>
        </div>
      )}
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Bản nháp #{data.draft.revisionNumber}</DialogTitle>
          <DialogDescription>
            Thời lượng: {data.draft.durationMinutes} phút · {data.draft.questions.length} câu hỏi ({data.draft.agenda.map((block) => `${block.title} ${block.durationMinutes}p`).join(' · ')})
          </DialogDescription>
        </DialogHeader>
        <ol className="space-y-3">{data.draft.questions.map((q) => {
          const badge = q.difficulty ? QUESTION_DIFFICULTY_META[q.difficulty] : null
          return <li key={q.orderIndex} className="rounded-md border p-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant="secondary" className="text-[11px] font-normal">{QUESTION_CATEGORY_LABELS[q.category] ?? q.category}</Badge>
              {badge && <Badge variant="outline" className={badge.className}>{badge.label}</Badge>}
              {q.targetSkillOrGap && <span className="text-xs text-muted-foreground">· Trọng tâm: {q.targetSkillOrGap}</span>}
            </div>
            <p className="mt-1.5 font-medium">{q.orderIndex + 1}. {q.questionText}</p>
            <p className="mt-1 text-sm text-muted-foreground">{q.rationale}</p>
            <p className="mt-2 text-xs">Căn cứ: {q.contextCitation ?? 'Trao đổi kỳ vọng đãi ngộ / Câu hỏi mở'}</p>
            <details className="mt-2 rounded bg-muted/40 px-2.5 py-1.5 text-xs">
              <summary className="cursor-pointer font-medium text-muted-foreground">Xem tiêu chí đánh giá (Rubric)</summary>
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                <div><span className="font-medium text-rose-700 dark:text-rose-400">Chưa đạt:</span> {q.evaluationRubric.poor}</div>
                <div><span className="font-medium text-amber-700 dark:text-amber-400">Đạt:</span> {q.evaluationRubric.acceptable}</div>
                <div><span className="font-medium text-emerald-700 dark:text-emerald-400">Tốt:</span> {q.evaluationRubric.excellent}</div>
              </div>
            </details>
          </li>
        })}</ol>
        <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
          <Button type="button" variant="outline" onClick={() => { setDismissedDraftId(data.draft!.revisionId); setDraftDialogOpen(false) }}>Giữ bản hiện tại</Button>
          <AlertDialog><AlertDialogTrigger asChild><Button disabled={archived || busy}>Dùng bản nháp này</Button></AlertDialogTrigger><AlertDialogContent><AlertDialogHeader><AlertDialogTitle>Thay kế hoạch đang sử dụng?</AlertDialogTitle><AlertDialogDescription>{isDirty ? 'Bạn có thay đổi chưa lưu. Hãy đóng cửa sổ và lưu hoặc hủy thay đổi trước khi áp dụng bản nháp.' : 'Bản đang dùng vẫn được giữ trong lịch sử.'}</AlertDialogDescription></AlertDialogHeader><AlertDialogFooter><AlertDialogCancel>Đóng</AlertDialogCancel><AlertDialogAction disabled={isDirty || actions.activate.isPending} onClick={() => actions.activate.mutate({ revisionId: data.draft!.revisionId, version }, { onSuccess: () => { setDraftDialogOpen(false); setDismissedDraftId(null); onDirtyChange(false); setEditorEpoch((value) => value + 1); toast.success('Đã áp dụng bản nháp thành công.') }, onError: (error) => toast.error(getErrorMessage(error, 'Không thể áp dụng bản nháp.')) })}>Xác nhận dùng bản nháp</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>
        </div>
      </DialogContent></Dialog>}
    <Tabs defaultValue="plan"><TabsList className="h-auto max-w-full flex-wrap"><TabsTrigger value="plan">Kế hoạch & Câu hỏi</TabsTrigger><TabsTrigger value="preferences">Tiêu chí ưu tiên</TabsTrigger><TabsTrigger value="compensation">Đãi ngộ Gross/Net</TabsTrigger></TabsList>
      <TabsContent value="plan" className="mt-4 data-[state=inactive]:hidden" forceMount>{data.activePlan ? <PlanEditor key={`${data.activePlan.planId}:${editorEpoch}`} content={data.activePlan} version={version} disabled={archived || busy} groundingSources={data.groundingSources} onSave={save} onDirtyChange={onDirtyChange} /> : <div className="rounded-lg border border-dashed p-8 text-center"><p className="font-medium">{data.state === 'running' ? 'Đang chuẩn bị câu hỏi theo hồ sơ' : 'Kế hoạch phỏng vấn chưa sẵn sàng'}</p><p className="mt-2 text-sm text-muted-foreground">Trạng thái tự cập nhật. Khi tác vụ hoàn tất, kế hoạch và câu hỏi sẽ xuất hiện ở đây.</p></div>}</TabsContent>
      <TabsContent value="preferences" className="mt-4"><ManagerPreferenceForm campaignId={campaignId} screeningId={screeningId} disabled={archived} suggestedTopics={data.activePlan?.source === 'manual' ? data.activePlan.questions.filter((question) => ['technical_depth', 'missing_skill', 'project_probe'].includes(question.category)).map((question) => question.targetSkillOrGap).filter(Boolean) : []} /></TabsContent>
      <TabsContent value="compensation" className="mt-4 data-[state=inactive]:hidden" forceMount><CompensationPanel campaignId={campaignId} screeningId={screeningId} disabled={archived} onSaved={(id) => { setCalculationId(id); setIncludeCalculation(Boolean(id)) }} /></TabsContent>
    </Tabs>
    <Dialog open={generateDialogOpen} onOpenChange={setGenerateDialogOpen}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{data.activePlan ? 'Chọn mức độ cho bản nháp mới' : 'Chọn mức độ câu hỏi phỏng vấn'}</DialogTitle>
          <DialogDescription>
            {data.activePlan
              ? 'Chọn độ khó phù hợp với ứng viên. Kế hoạch hiện tại vẫn được giữ nguyên cho đến khi bạn xác nhận dùng bản nháp.'
              : 'Chọn độ khó phù hợp với trình độ ứng viên để hệ thống sinh bộ câu hỏi bám sát CV và JD.'}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-2.5" role="radiogroup" aria-label="Mức độ câu hỏi phỏng vấn">
          {PLAN_DIFFICULTY_OPTIONS.map((option) => {
            const selected = difficulty === option.value
            return (
              <button
                key={option.value}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => setDifficulty(option.value)}
                className={cn(
                  'w-full rounded-lg border p-3 text-left transition-colors',
                  selected ? 'border-primary bg-primary/5 ring-1 ring-primary/40' : 'hover:border-primary/40 hover:bg-muted/40',
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium">{option.title}</span>
                  <Badge variant="outline" className={option.tagClass}>{option.tag}</Badge>
                </div>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{option.description}</p>
              </button>
            )
          })}
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => setGenerateDialogOpen(false)}>Hủy</Button>
          <Button type="button" disabled={archived || busy} onClick={() => { void triggerGeneration(difficulty) }}>
            {data.activePlan ? 'Bắt đầu sinh bản nháp' : 'Bắt đầu tạo kế hoạch'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    {sourceViewerOpen && data.groundingSources && (
      <CitationPickerDialog
        open={sourceViewerOpen}
        onOpenChange={setSourceViewerOpen}
        initialSource="cv"
        sources={data.groundingSources}
      />
    )}
    {emailModalOpen && (
      <Suspense fallback={null}>
        <EmailDraftModal
          open={emailModalOpen}
          onOpenChange={setEmailModalOpen}
          screeningId={screeningId}
          maskedCode={data.maskedCode ?? maskedCode}
          candidateName={reveal.data?.fullName}
          candidateEmail={reveal.data?.email}
          positionTitle={summary?.jobTitle ?? campaign.data?.name}
          onRevealContact={() => reveal.mutateAsync()}
        />
      </Suspense>
    )}
  </div>
}
