import { AlertCircle, CheckCircle2, ChevronDown, ChevronUp, Clock, Sparkles, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { useInterviewGenerationQueue, type TrackedInterviewGeneration } from '@/contexts/interview-generation-queue-context'
import { formatInterviewJobError } from '@/features/interviews/difficulty'
import { cn } from '@/lib/utils'

const activeStatuses = new Set(['pending', 'running'])
const statusLabel: Record<TrackedInterviewGeneration['status'], string> = {
  pending: 'Đang chờ tạo câu hỏi...', running: 'Đang tạo câu hỏi theo hồ sơ...', ready: 'Đã tạo xong bộ câu hỏi', failed: 'Tạo câu hỏi thất bại', cancelled: 'Tác vụ đã dừng',
}

export default function InterviewGenerationProgressWidget() {
  const { jobs, isMinimized, setMinimized, dismiss, dismissAll } = useInterviewGenerationQueue()
  if (jobs.length === 0) return null
  const active = jobs.filter((job) => activeStatuses.has(job.status))
  const failed = jobs.filter((job) => job.status === 'failed').length
  const title = active.length > 0 ? `Đang tạo câu hỏi (${active.length})` : failed > 0 ? `Tạo câu hỏi thất bại (${failed})` : jobs.some((job) => job.status === 'cancelled') ? 'Có tác vụ đã dừng' : `Đã tạo xong câu hỏi (${jobs.length})`
  return <div className="fixed right-4 bottom-4 z-50 w-[400px] max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl border bg-background shadow-2xl ring-1 ring-black/5 dark:ring-white/10" role="status" aria-live="polite">
    <div className={cn('flex cursor-pointer items-center justify-between gap-2 px-4 py-3 text-sm font-medium select-none', active.length > 0 ? 'bg-slate-900 text-white dark:bg-slate-800' : failed > 0 ? 'bg-rose-950 text-white' : 'bg-emerald-950 text-white dark:bg-emerald-900')} onClick={() => setMinimized(!isMinimized)}>
      <div className="flex min-w-0 flex-1 items-center gap-2.5">{active.length > 0 ? <Spinner className="size-4 shrink-0 text-sky-400" /> : failed > 0 ? <AlertCircle className="size-4 shrink-0 text-rose-400" /> : <CheckCircle2 className="size-4 shrink-0 text-emerald-400" />}<span className="truncate">{title}</span></div>
      <div className="flex shrink-0 items-center gap-0.5" onClick={(event) => event.stopPropagation()}><Button type="button" variant="ghost" size="icon" className="size-7 text-white/80 hover:bg-white/10 hover:text-white" onClick={() => setMinimized(!isMinimized)} title={isMinimized ? 'Mở rộng' : 'Thu gọn'}>{isMinimized ? <ChevronUp className="size-4" /> : <ChevronDown className="size-4" />}</Button>{active.length === 0 && <Button type="button" variant="ghost" size="icon" className="size-7 text-white/80 hover:bg-white/10 hover:text-white" onClick={dismissAll} title="Đóng"><X className="size-4" /></Button>}</div>
    </div>
    {!isMinimized && <div className="max-h-[300px] overflow-y-auto divide-y">{jobs.map((job) => { const isActive = activeStatuses.has(job.status); return <div key={job.id} className="space-y-2 p-3.5"><div className="flex items-center justify-between gap-2 text-xs"><span className="flex min-w-0 items-center gap-1.5 font-medium"><Sparkles className="size-3.5 shrink-0 text-primary" /><span className="truncate">{job.maskedCode} · {job.status === 'pending' && (job.attempts ?? 0) > 0 ? 'Đang chờ thử lại...' : statusLabel[job.status]}</span></span>{!isActive && <button type="button" onClick={() => dismiss(job.id)} className="text-muted-foreground hover:text-foreground" title="Ẩn tác vụ"><X className="size-3.5" /></button>}</div><div className="flex justify-between text-[11px] text-muted-foreground"><span>Tiến độ ước tính</span><span>{job.progressPercent}%</span></div><div role="progressbar" aria-label={`Tiến độ ước tính cho ${job.maskedCode}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progressPercent} className="h-1.5 w-full overflow-hidden rounded-full bg-muted"><div className={cn('h-full rounded-full transition-all duration-500', job.status === 'failed' ? 'bg-rose-500' : isActive ? 'bg-primary' : 'bg-emerald-500')} style={{ width: `${job.progressPercent}%` }} /></div>{isActive && <p className="flex items-center gap-1 text-[11px] text-muted-foreground"><Clock className="size-3" /> Trạng thái sẽ tự cập nhật</p>}{job.status === 'failed' && job.errorMessage && <p className="text-[11px] text-destructive">{formatInterviewJobError(job.errorMessage)}</p>}</div> })}</div>}
  </div>
}
