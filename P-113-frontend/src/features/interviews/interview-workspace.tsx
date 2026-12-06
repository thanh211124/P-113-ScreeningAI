import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Download, Mail, Sparkles, Unlock } from 'lucide-react'
import { toast } from 'sonner'

const EmailDraftModal = lazy(() => import('@/features/interviews/email-draft-modal'))
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import ErrorState from '@/components/error-state'
import PlanEditor from '@/features/interviews/plan-editor'
import CompensationPanel from '@/features/interviews/compensation-panel'
import ManagerPreferenceForm from '@/features/interviews/manager-preference-form'
import { exportInterview, revealInterviewContact } from '@/api/interviews'
import { getErrorMessage } from '@/api/api-error'
import { useCampaign } from '@/hooks/use-campaigns'
import { useInterviewActions, useInterviewPlan } from '@/hooks/use-interviews'
import type { InterviewContent } from '@/types/interviews'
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
  const observedJobs = useRef(new Set<string>())
  const reveal = useMutation({ mutationFn: () => revealInterviewContact(campaignId, screeningId) })
  const exporter = useMutation({ mutationFn: ({ format, questionsOnly = false }: { format: 'md' | 'pdf'; questionsOnly?: boolean }) => exportInterview(campaignId, screeningId, {
    format, expectedVersion: plan.data?.activeVersion ?? 0, questionsOnly,
    includePii: questionsOnly ? false : includePii,
    calculationId: questionsOnly ? undefined : includeCalculation ? calculationId : undefined,
  }), onSuccess: () => toast.success('Đã bắt đầu tải tài liệu.'), onError: (error) => toast.error(getErrorMessage(error, 'Không xuất được tài liệu.')) })
  const version = plan.data?.activeVersion ?? 0
  const archived = campaign.data?.status === 'archived'
  const busy = actions.generate.isPending || actions.activate.isPending || actions.save.isPending
  const actionError = actions.activate.error || exporter.error || reveal.error
  const resetReveal = reveal.reset
  useEffect(() => {
    const job = plan.data?.job
    if (!job || actions.generate.isPending || (job.state !== 'pending' && job.state !== 'running' && job.state !== 'failed')) return
    if (generationQueue.jobs.some((tracked) => tracked.serverJobId === job.id || (tracked.campaignId === campaignId && tracked.screeningId === screeningId && !tracked.serverJobId && (tracked.status === 'pending' || tracked.status === 'running')))) {
      observedJobs.current.add(job.id)
      return
    }
    if (observedJobs.current.has(job.id)) return
    observedJobs.current.add(job.id)
    generationQueue.track({ campaignId, screeningId, serverJobId: job.id, maskedCode: plan.data?.maskedCode || maskedCode, attempts: job.attempts, status: job.state, progressPercent: job.state === 'pending' ? 25 : job.state === 'running' ? 65 : 0, errorMessage: job.state === 'failed' ? job.errorCode || 'Không có mã lỗi từ máy chủ.' : null })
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
  if (plan.isLoading) return <Skeleton className="h-80 w-full" />
  if (plan.isError) return <ErrorState message={getErrorMessage(plan.error, 'Không truy cập được vòng phỏng vấn.')} onRetry={() => void plan.refetch()} />
  const data = plan.data
  if (!data) return null
  const statusLabel: Record<string, string> = { not_generated: 'Chưa tạo', pending: 'Chờ tạo kế hoạch', running: 'Đang tạo câu hỏi', failed: 'Tạo kế hoạch chưa thành công', ready: 'Sẵn sàng phỏng vấn', ready_with_draft: 'Có bản nháp mới', cancelled: 'Tác vụ đã dừng' }
  return <div className="space-y-5 rounded-lg border bg-card p-4 md:p-6">
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="text-xl font-semibold">{data.maskedCode ?? maskedCode}</h2><div className="mt-2 flex gap-2"><Badge variant="secondary">{statusLabel[data.state] ?? data.state}</Badge>{archived && <Badge variant="outline">Đợt đã lưu trữ</Badge>}</div></div>
      <div className="flex flex-wrap gap-2">
        <Button variant={data.activePlan ? "outline" : "default"} size="sm" disabled={archived || busy || data.job?.state === 'pending' || data.job?.state === 'running'} onClick={() => { const mode = data.activePlan ? 'regenerate' : data.job?.state === 'failed' ? 'retry' : 'initial'; const id = generationQueue.track({ campaignId, screeningId, maskedCode: data.maskedCode ?? maskedCode, status: 'pending', progressPercent: 10 }); actions.generate.mutate({ mode, version }, { onSuccess: (result) => { const job = result.job; const status = job?.state === 'succeeded' ? 'ready' : job?.state; if (status === 'pending' || status === 'running' || status === 'ready' || status === 'failed' || status === 'cancelled') { generationQueue.update(id, { serverJobId: job?.id, attempts: job?.attempts, status, progressPercent: status === 'pending' ? 25 : status === 'running' ? 65 : status === 'ready' ? 100 : 10, errorMessage: status === 'failed' ? job?.errorCode || 'Không có mã lỗi từ máy chủ.' : null }) } else { generationQueue.update(id, { status: 'failed', errorMessage: 'Không nhận được trạng thái tác vụ từ máy chủ.' }) } }, onError: (error) => generationQueue.update(id, { status: 'failed', errorMessage: getErrorMessage(error) }) }) }}><Sparkles className="mr-2 size-4" />{data.activePlan ? 'Sinh lại thành bản nháp' : data.job?.state === 'failed' ? 'Thử tạo lại' : 'Tạo kế hoạch'}</Button>
        {data.activePlan && <Dialog><DialogTrigger asChild><Button variant="outline" size="sm" disabled={data.sourceChanged || busy || exporter.isPending}><Download className="mr-2 size-4" />Xuất</Button></DialogTrigger><DialogContent><DialogHeader><DialogTitle>Xuất tài liệu phỏng vấn</DialogTitle></DialogHeader>
          {isDirty && <p role="alert" className="text-sm text-amber-700">Có thay đổi chưa lưu. Hãy đóng cửa sổ và lưu thay đổi trước khi xuất, hoặc xuất phiên bản đã lưu.</p>}
          <Button variant="outline" onClick={() => exporter.mutate({ format: 'pdf', questionsOnly: true })} disabled={exporter.isPending}>Xuất câu hỏi (PDF){isDirty ? ' · bản đã lưu' : ''}</Button>
          <details className="space-y-3 rounded-md border p-3"><summary className="cursor-pointer text-sm font-medium">Phiếu cho hội đồng</summary><div className="mt-3 space-y-3"><label className="flex items-center gap-2 text-sm"><Checkbox checked={includePii} onCheckedChange={(checked) => setIncludePii(checked === true)} />Kèm thông tin liên hệ</label><label className="flex items-center gap-2 text-sm"><Checkbox checked={includeCalculation} disabled={!calculationId} onCheckedChange={(checked) => setIncludeCalculation(checked === true)} />Kèm bản tính đã lưu</label><div className="flex gap-2">{(['md', 'pdf'] as const).map((format) => <Button key={format} variant="outline" disabled={exporter.isPending} onClick={() => exporter.mutate({ format })}>Xuất {format === 'md' ? 'Markdown' : 'PDF'}{isDirty ? ' · bản đã lưu' : ''}</Button>)}</div></div></details>
        </DialogContent></Dialog>}
        <Button
          size="sm"
          disabled={archived}
          onMouseEnter={() => { void import('@/features/interviews/email-draft-modal') }}
          onClick={() => setEmailModalOpen(true)}
        >
          <Mail className="mr-2 size-4" />Soạn email mời
        </Button></div>
    </header>
    {data.sourceChanged && <p role="alert" className="rounded-md border p-3 text-sm">Nguồn hồ sơ hoặc lần duyệt đã thay đổi. Hãy sinh và duyệt bản nháp mới trước khi xuất phiếu.</p>}
    {actionError && <p role="alert" className="text-sm text-destructive">{getErrorMessage(actionError, 'Không thực hiện được thao tác.')}</p>}
    <section className="rounded-md border bg-muted/30 p-3">
      <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm">Thông tin liên hệ · Việc mở thông tin được ghi nhận.</p><Button variant="outline" size="sm" disabled={reveal.isPending} onClick={() => reveal.data ? reveal.reset() : reveal.mutate()}><Unlock className="mr-2 size-4" />{reveal.isPending ? 'Đang mở…' : reveal.data ? 'Ẩn thông tin liên hệ' : 'Mở thông tin liên hệ'}</Button></div>
      {reveal.data && <div className="mt-3 flex flex-wrap items-center gap-4 text-sm"><strong>{reveal.data.fullName}</strong><span>{reveal.data.email}</span><span>{reveal.data.phone ?? 'Chưa có số điện thoại'}</span></div>}
    </section>
    {data.draft && <Dialog><div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-primary/30 bg-primary/5 p-3"><p className="text-sm">Có bộ câu hỏi mới cần xem. Bản hiện tại vẫn đang được sử dụng.</p><DialogTrigger asChild><Button>Xem bản nháp</Button></DialogTrigger></div><DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-3xl"><DialogHeader><DialogTitle>Bản nháp #{data.draft.revisionNumber}</DialogTitle></DialogHeader>
      <ol className="space-y-4">{data.draft.questions.map((q) => <li key={q.orderIndex} className="rounded-md border p-3"><p className="font-medium">{q.orderIndex + 1}. {q.questionText}</p><p className="mt-1 text-sm text-muted-foreground">{q.rationale}</p><p className="mt-2 text-xs">Căn cứ: {q.contextCitation ?? 'Trao đổi kỳ vọng đãi ngộ'}</p></li>)}</ol>
      <AlertDialog><AlertDialogTrigger asChild><Button disabled={archived || busy}>Dùng bản nháp này</Button></AlertDialogTrigger><AlertDialogContent><AlertDialogHeader><AlertDialogTitle>Thay kế hoạch đang sử dụng?</AlertDialogTitle><AlertDialogDescription>{isDirty ? 'Bạn có thay đổi chưa lưu. Hãy đóng cửa sổ và lưu hoặc hủy thay đổi trước khi áp dụng bản nháp.' : 'Bản đang dùng vẫn được giữ trong lịch sử.'}</AlertDialogDescription></AlertDialogHeader><AlertDialogFooter><AlertDialogCancel>Đóng</AlertDialogCancel><AlertDialogAction disabled={isDirty} onClick={() => actions.activate.mutate({ revisionId: data.draft!.revisionId, version }, { onSuccess: () => { setEditorEpoch((value) => value + 1); toast.success('Đã áp dụng bản nháp thành công.') } })}>Xác nhận dùng bản nháp</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>
    </DialogContent></Dialog>}
    <Tabs defaultValue="plan"><TabsList className="h-auto max-w-full flex-wrap"><TabsTrigger value="plan">Kế hoạch & Câu hỏi</TabsTrigger><TabsTrigger value="preferences">Tiêu chí ưu tiên</TabsTrigger><TabsTrigger value="compensation">Đãi ngộ Gross/Net</TabsTrigger></TabsList>
      <TabsContent value="plan" className="mt-4 data-[state=inactive]:hidden" forceMount>{data.activePlan ? <PlanEditor key={`${data.activePlan.planId}:${editorEpoch}`} content={data.activePlan} version={version} disabled={archived || busy} onSave={save} onDirtyChange={onDirtyChange} /> : <div className="rounded-lg border border-dashed p-8 text-center"><p className="font-medium">{data.state === 'running' ? 'Đang chuẩn bị câu hỏi theo hồ sơ' : 'Kế hoạch phỏng vấn chưa sẵn sàng'}</p><p className="mt-2 text-sm text-muted-foreground">Trạng thái tự cập nhật. Khi tác vụ hoàn tất, kế hoạch và câu hỏi sẽ xuất hiện ở đây.</p></div>}</TabsContent>
      <TabsContent value="preferences" className="mt-4"><ManagerPreferenceForm campaignId={campaignId} screeningId={screeningId} disabled={archived} suggestedTopics={data.activePlan?.source === 'manual' ? data.activePlan.questions.filter((question) => ['technical_depth', 'missing_skill', 'project_probe'].includes(question.category)).map((question) => question.targetSkillOrGap).filter(Boolean) : []} /></TabsContent>
      <TabsContent value="compensation" className="mt-4"><CompensationPanel campaignId={campaignId} screeningId={screeningId} disabled={archived} onSaved={(id) => { setCalculationId(id); setIncludeCalculation(Boolean(id)) }} /></TabsContent>
    </Tabs>
    {emailModalOpen && (
      <Suspense fallback={null}>
        <EmailDraftModal open={emailModalOpen} onOpenChange={setEmailModalOpen} screeningId={screeningId} maskedCode={data.maskedCode ?? maskedCode} />
      </Suspense>
    )}
  </div>
}
