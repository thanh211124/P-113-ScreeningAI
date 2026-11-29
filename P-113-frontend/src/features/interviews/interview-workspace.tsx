import { useEffect, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Download, RefreshCw, Sparkles, Unlock } from 'lucide-react'
import { toast } from 'sonner'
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

interface Props { campaignId: string; screeningId: string; maskedCode: string }

const jobErrorMessage: Record<string, string> = {
  INTERVIEW_LLM_PAYMENT_REQUIRED: 'OpenRouter trả lỗi 402: tài khoản chưa đủ credit cho mô hình đã chọn. Nạp credit hoặc chọn mô hình miễn phí trước khi thử tạo lại.',
  INTERVIEW_LLM_AUTH_FAILED: 'Khóa API của dịch vụ AI không hợp lệ. Kiểm tra OPENAI_API_KEY.',
  INTERVIEW_LLM_MODEL_NOT_FOUND: 'Dịch vụ AI không tìm thấy mô hình đã chọn. Kiểm tra MODEL_GENERATE.',
  INTERVIEW_LLM_RATE_LIMITED: 'Dịch vụ AI đang giới hạn số yêu cầu. Hãy thử lại sau.',
  INTERVIEW_LLM_TIMEOUT: 'Model miễn phí phản hồi quá lâu. Hãy thử lại sau hoặc chọn model khác.',
  INTERVIEW_PLAN_SCHEMA_INVALID: 'Model trả lời không đúng cấu trúc kế hoạch. Hãy thử lại hoặc chọn model khác.',
  INTERVIEW_PLAN_INVALID: 'Câu hỏi model tạo ra chưa có đủ căn cứ CV/JD. Hãy thử lại hoặc chọn model khác.',
}

export default function InterviewWorkspace({ campaignId, screeningId, maskedCode }: Props) {
  const plan = useInterviewPlan(campaignId, screeningId)
  const campaign = useCampaign(campaignId)
  const actions = useInterviewActions(campaignId, screeningId)
  const generationQueue = useInterviewGenerationQueue()
  const [includePii, setIncludePii] = useState(false)
  const [calculationId, setCalculationId] = useState<string>()
  const [includeCalculation, setIncludeCalculation] = useState(false)
  const [editorEpoch, setEditorEpoch] = useState(0)
  const reveal = useMutation({ mutationFn: () => revealInterviewContact(campaignId, screeningId) })
  const exporter = useMutation({ mutationFn: ({ format, questionsOnly = false }: { format: 'md' | 'pdf'; questionsOnly?: boolean }) => exportInterview(campaignId, screeningId, {
    format, expectedVersion: plan.data?.activeVersion ?? 0, questionsOnly,
    includePii: questionsOnly ? false : includePii,
    calculationId: questionsOnly ? undefined : includeCalculation ? calculationId : undefined,
  }) })
  const version = plan.data?.activeVersion ?? 0
  const archived = campaign.data?.status === 'archived'
  const busy = actions.generate.isPending || actions.activate.isPending || actions.save.isPending
  const actionError = actions.generate.error || actions.activate.error || exporter.error || reveal.error
  const resetReveal = reveal.reset
  useEffect(() => {
    const tracked = generationQueue.jobs.find((job) => job.campaignId === campaignId && job.screeningId === screeningId)
    if (!tracked || !plan.data?.job) return
    const job = plan.data.job
    const status = job.state as 'pending' | 'running' | 'ready' | 'failed' | 'cancelled'
    if (tracked.status !== status || tracked.errorMessage !== job.errorCode) {
      generationQueue.update(tracked.id, { status, errorMessage: job.errorCode })
    }
  }, [campaignId, generationQueue, plan.data?.job, screeningId])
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
      <div><h2 className="text-xl font-semibold">{data.maskedCode ?? maskedCode}</h2><div className="mt-2 flex gap-2"><Badge variant="secondary">{statusLabel[data.state] ?? data.state}</Badge><Badge variant="outline">v{version}</Badge>{archived && <Badge variant="outline">Đợt đã lưu trữ</Badge>}</div></div>
      <div className="flex flex-wrap gap-2"><Button variant="outline" size="sm" onClick={() => void plan.refetch()}><RefreshCw className="mr-2 size-4" />Tải trạng thái</Button>
        <Button variant="outline" size="sm" disabled={archived || busy || data.job?.state === 'pending' || data.job?.state === 'running'} onClick={() => { const mode = data.activePlan ? 'regenerate' : data.job?.state === 'failed' ? 'retry' : 'initial'; const id = generationQueue.track({ campaignId, screeningId, maskedCode: data.maskedCode ?? maskedCode, status: 'pending' }); actions.generate.mutate({ mode, version }, { onError: (error) => generationQueue.update(id, { status: 'failed', errorMessage: getErrorMessage(error) }) }) }}><Sparkles className="mr-2 size-4" />{data.activePlan ? 'Sinh lại thành bản nháp' : data.job?.state === 'failed' ? 'Thử tạo lại' : 'Tạo kế hoạch'}</Button>
        <Button variant="outline" size="sm" disabled={!data.activePlan || data.sourceChanged || busy || exporter.isPending} onClick={() => exporter.mutate({ format: 'pdf', questionsOnly: true })}><Download className="mr-2 size-4" />{exporter.isPending ? 'Đang xuất PDF…' : 'Xuất PDF câu hỏi'}</Button></div>
    </header>
    {data.sourceChanged && <p role="alert" className="rounded-md border p-3 text-sm">Nguồn hồ sơ hoặc lần duyệt đã thay đổi. Hãy sinh và duyệt bản nháp mới trước khi xuất phiếu.</p>}
    {data.job?.errorCode && <p role="alert" className="text-sm text-destructive">{jobErrorMessage[data.job.errorCode] ?? `Tác vụ chưa hoàn tất (${data.job.attempts} lần thử; mã lỗi: ${data.job.errorCode}).`}</p>}
    {actionError && <p role="alert" className="text-sm text-destructive">{getErrorMessage(actionError, 'Không thực hiện được thao tác.')}</p>}
    <section className="rounded-md border bg-muted/30 p-3">
      <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm">Thông tin liên hệ chỉ mở sau HR duyệt và được ghi kiểm toán.</p><Button variant="outline" size="sm" disabled={reveal.isPending} onClick={() => reveal.mutate()}><Unlock className="mr-2 size-4" />{reveal.isPending ? 'Đang mở…' : 'Mở thông tin liên hệ'}</Button></div>
      {reveal.data && <div className="mt-3 flex flex-wrap items-center gap-4 text-sm"><strong>{reveal.data.fullName}</strong><span>{reveal.data.email}</span><span>{reveal.data.phone ?? 'Chưa có số điện thoại'}</span><Button type="button" variant="ghost" size="sm" onClick={() => reveal.reset()}>Ẩn lại</Button></div>}
    </section>
    {data.draft && <Dialog><DialogTrigger asChild><Button variant="outline">Xem bản nháp mới trước khi thay thế</Button></DialogTrigger><DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-3xl"><DialogHeader><DialogTitle>Bản nháp #{data.draft.revisionNumber}</DialogTitle></DialogHeader>
      <ol className="space-y-4">{data.draft.questions.map((q) => <li key={q.orderIndex} className="rounded-md border p-3"><p className="font-medium">{q.orderIndex + 1}. {q.questionText}</p><p className="mt-1 text-sm text-muted-foreground">{q.rationale}</p><p className="mt-2 text-xs">Căn cứ: {q.contextCitation ?? 'Trao đổi kỳ vọng đãi ngộ'}</p></li>)}</ol>
      <AlertDialog><AlertDialogTrigger asChild><Button disabled={archived || busy}>Dùng bản nháp này</Button></AlertDialogTrigger><AlertDialogContent><AlertDialogHeader><AlertDialogTitle>Thay kế hoạch đang sử dụng?</AlertDialogTitle><AlertDialogDescription>Bản đang dùng vẫn được giữ trong lịch sử. Nội dung đã sửa trên màn hình cần lưu trước khi thay thế.</AlertDialogDescription></AlertDialogHeader><AlertDialogFooter><AlertDialogCancel>Hủy</AlertDialogCancel><AlertDialogAction onClick={() => actions.activate.mutate({ revisionId: data.draft!.revisionId, version }, { onSuccess: () => setEditorEpoch((value) => value + 1) })}>Xác nhận dùng bản nháp</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>
    </DialogContent></Dialog>}
    <Tabs defaultValue="plan"><TabsList><TabsTrigger value="plan">Kế hoạch & Câu hỏi</TabsTrigger><TabsTrigger value="preferences">Tiêu chí ưu tiên</TabsTrigger><TabsTrigger value="compensation">Đãi ngộ Gross/Net</TabsTrigger></TabsList>
      <TabsContent value="plan" className="mt-4">{data.activePlan ? <PlanEditor key={`${data.activePlan.planId}:${editorEpoch}`} content={data.activePlan} version={version} disabled={archived || busy} onSave={save} /> : <div className="rounded-lg border border-dashed p-8 text-center"><p className="font-medium">{data.state === 'running' ? 'Đang chuẩn bị câu hỏi theo hồ sơ' : 'Kế hoạch phỏng vấn chưa sẵn sàng'}</p><p className="mt-2 text-sm text-muted-foreground">Trạng thái tự cập nhật. Khi tác vụ hoàn tất, kế hoạch và câu hỏi sẽ xuất hiện ở đây.</p></div>}</TabsContent>
      <TabsContent value="preferences" className="mt-4"><ManagerPreferenceForm campaignId={campaignId} screeningId={screeningId} disabled={archived} suggestedTopics={data.activePlan?.source === 'manual' ? data.activePlan.questions.filter((question) => ['technical_depth', 'missing_skill', 'project_probe'].includes(question.category)).map((question) => question.targetSkillOrGap).filter(Boolean) : []} /></TabsContent>
      <TabsContent value="compensation" className="mt-4"><CompensationPanel campaignId={campaignId} screeningId={screeningId} disabled={archived} onSaved={(id) => { setCalculationId(id); setIncludeCalculation(Boolean(id)) }} /></TabsContent>
    </Tabs>
    {data.activePlan && <footer className="space-y-3 border-t pt-4"><h3 className="font-semibold">Xuất phiếu cho hội đồng</h3><div className="flex flex-wrap gap-4 text-sm">
      <label className="flex items-center gap-2"><Checkbox checked={includePii} onCheckedChange={(checked) => setIncludePii(checked === true)} />Kèm thông tin liên hệ (ghi audit)</label>
      <label className="flex items-center gap-2"><Checkbox checked={includeCalculation} disabled={!calculationId} onCheckedChange={(checked) => setIncludeCalculation(checked === true)} />Kèm bản tính đã lưu</label></div>
      <p className="text-xs text-muted-foreground">Phiếu dùng phiên bản đã lưu. Lưu nội dung đang sửa trước khi xuất.</p>
      <div className="flex gap-2">{(['md', 'pdf'] as const).map((format) => <Button key={format} variant="outline" disabled={exporter.isPending || data.sourceChanged} onClick={() => exporter.mutate({ format })}><Download className="mr-2 size-4" />Xuất {format === 'md' ? 'Markdown' : 'PDF'}</Button>)}</div>
    </footer>}
  </div>
}
