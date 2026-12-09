import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  FileText,
  Sparkles,
  X,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { useExtractionQueue, type TrackedExtractionBatch } from '@/contexts/extraction-queue-context'
import VerdictBadge from '@/features/screenings/components/verdict-badge'
import { cn } from '@/lib/utils'

function isBatchActive(batch: TrackedExtractionBatch): boolean {
  if (batch.status === 'uploading') return true
  if (batch.status !== 'queued' && batch.status !== 'processing') return false
  const doneCount = batch.processedCount + batch.duplicateCount + batch.failedCount
  if (batch.totalFiles > 0 && batch.queuedCount === 0 && batch.processingCount === 0 && doneCount >= batch.totalFiles) {
    return false
  }
  return true
}

export default function ExtractionProgressWidget() {
  const { batches, isOpen, isMinimized, setMinimized, dismissBatch, dismissAll } = useExtractionQueue()

  if (!isOpen || batches.length === 0) return null

  const activeBatches = batches.filter(isBatchActive)
  const hasActive = activeBatches.length > 0

  const totalFiles = batches.reduce((acc, b) => acc + b.totalFiles, 0)
  const totalDone = batches.reduce(
    (acc, b) => acc + b.processedCount + b.duplicateCount + b.failedCount,
    0,
  )
  const totalProcessed = batches.reduce((acc, b) => acc + b.processedCount, 0)
  const totalFailed = batches.reduce((acc, b) => acc + b.failedCount, 0)

  const headerTitle = hasActive
    ? `Đang trích xuất CV (${totalDone}/${totalFiles})`
    : totalFailed > 0 && totalProcessed === 0
      ? `Trích xuất thất bại (${totalFailed} lỗi)`
      : `Hoàn tất trích xuất ${totalProcessed}/${totalFiles} CV`

  return (
    <div
      className="fixed right-4 bottom-4 z-50 w-[400px] max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl border bg-background shadow-2xl ring-1 ring-black/5 dark:ring-white/10"
      role="status"
      aria-live="polite"
    >
      {/* Header Bar (Google Drive style) */}
      <div
        className={cn(
          'flex cursor-pointer items-center justify-between gap-2 px-4 py-3 text-sm font-medium select-none',
          hasActive
            ? 'bg-slate-900 text-white dark:bg-slate-800'
            : totalFailed > 0 && totalProcessed === 0
              ? 'bg-rose-950 text-white'
              : 'bg-emerald-950 text-white dark:bg-emerald-900',
        )}
        onClick={() => setMinimized(!isMinimized)}
      >
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          {hasActive ? (
            <Spinner className="size-4 shrink-0 text-sky-400" />
          ) : totalFailed > 0 && totalProcessed === 0 ? (
            <AlertCircle className="size-4 shrink-0 text-rose-400" />
          ) : (
            <CheckCircle2 className="size-4 shrink-0 text-emerald-400" />
          )}
          <span className="truncate">{headerTitle}</span>
        </div>

        <div className="flex shrink-0 items-center gap-0.5" onClick={(e) => e.stopPropagation()}>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-7 text-white/80 hover:bg-white/10 hover:text-white"
            onClick={() => setMinimized(!isMinimized)}
            title={isMinimized ? 'Mở rộng' : 'Thu gọn'}
          >
            {isMinimized ? <ChevronUp className="size-4" /> : <ChevronDown className="size-4" />}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-7 text-white/80 hover:bg-white/10 hover:text-white"
            onClick={dismissAll}
            title={hasActive ? 'Ẩn thanh tiến độ (trích xuất vẫn tiếp tục ở nền)' : 'Đóng'}
            aria-label={hasActive ? 'Ẩn thanh tiến độ' : 'Đóng'}
          >
            <X className="size-4" />
          </Button>
        </div>
      </div>

      {/* Body (collapsible — native scroll, avoids Radix display:table horizontal overflow) */}
      {!isMinimized && (
        <div className="max-h-[380px] overflow-x-hidden overflow-y-auto">
          <div className="divide-y">
            {batches.map((batch) => {
              const active = isBatchActive(batch)
              const done = batch.processedCount + batch.duplicateCount + batch.failedCount
              return (
                <div key={batch.localId} className="space-y-2.5 p-3.5">
                  {/* Batch Summary + Overall Progress Bar */}
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="flex min-w-0 flex-1 items-center gap-1.5 font-medium text-foreground">
                        <Sparkles className="size-3.5 shrink-0 text-primary" />
                        <span className="truncate">
                          {batch.status === 'uploading'
                            ? `Đang tải file lên (${batch.uploadPercent}%)...`
                            : active
                              ? `Tiến độ: ${done}/${batch.totalFiles} file (${batch.progressPercent}%)`
                              : `Hoàn tất: ${batch.processedCount} thành công` +
                                (batch.duplicateCount > 0 ? ` · ${batch.duplicateCount} trùng` : '') +
                                (batch.failedCount > 0 ? ` · ${batch.failedCount} lỗi` : '')}
                        </span>
                      </span>
                      <button
                        type="button"
                        onClick={() => dismissBatch(batch.localId)}
                        className="shrink-0 text-muted-foreground hover:text-foreground"
                        title={active ? 'Ẩn lô này (vẫn tiếp tục chạy ở nền)' : 'Ẩn lô này'}
                      >
                        <X className="size-3.5" />
                      </button>
                    </div>

                    {!active && batch.autoShortlistedCount > 0 && (
                      <p className="text-[11px] text-emerald-700 dark:text-emerald-400">
                        {batch.autoShortlistedCount} hồ sơ đạt ngưỡng đã chuyển sang tab &ldquo;Chờ HR duyệt&rdquo;.
                      </p>
                    )}

                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                      <div
                        className={cn(
                          'h-full rounded-full transition-all duration-500',
                          batch.status === 'failed'
                            ? 'bg-rose-500'
                            : active
                              ? 'bg-primary'
                              : 'bg-emerald-500',
                        )}
                        style={{ width: `${Math.max(4, batch.progressPercent)}%` }}
                      />
                    </div>
                  </div>

                  {/* Per-File Extraction Status List */}
                  <ul className="space-y-1.5">
                    {batch.items.map((item, idx) => (
                      <li
                        key={item.id || `${item.filename}-${idx}`}
                        className="grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-2 overflow-hidden rounded-lg border bg-muted/20 px-2.5 py-2 text-xs"
                      >
                        <div className="flex min-w-0 items-center gap-2 overflow-hidden">
                          {item.status === 'queued' && (
                            <Clock className="size-3.5 shrink-0 text-muted-foreground" />
                          )}
                          {item.status === 'processing' && (
                            <Spinner className="size-3.5 shrink-0 text-primary" />
                          )}
                          {item.status === 'processed' && (
                            <CheckCircle2 className="size-3.5 shrink-0 text-emerald-600" />
                          )}
                          {item.status === 'duplicate' && (
                            <Copy className="size-3.5 shrink-0 text-amber-600" />
                          )}
                          {item.status === 'failed' && (
                            <AlertCircle className="size-3.5 shrink-0 text-rose-600" />
                          )}

                          <div className="min-w-0 flex-1 overflow-hidden">
                            <div className="flex min-w-0 items-center gap-1.5">
                              <FileText className="size-3 shrink-0 text-muted-foreground" />
                              <span className="block truncate font-medium" title={item.filename}>
                                {item.filename}
                              </span>
                            </div>
                            <p className="truncate text-[11px] text-muted-foreground">
                              {item.status === 'processed'
                                ? item.maskedCode || 'Đã sàng lọc xong'
                                : item.status === 'failed' || item.status === 'duplicate'
                                  ? item.errorMessage || item.stageLabel || item.errorCode
                                  : item.stageLabel || (item.status === 'processing' ? 'Đang xử lý...' : 'Đang chờ...')}
                            </p>
                          </div>
                        </div>

                        <div className="flex shrink-0 flex-col items-end gap-1">
                          <div className="flex items-center gap-1">
                            {(item.attachmentCount ?? 0) > 0 && (
                              <Badge variant="outline" className="px-1 py-0 text-[10px]">
                                +{item.attachmentCount}
                              </Badge>
                            )}
                            {item.status === 'processed' && (
                              <span className="font-semibold tabular-nums text-foreground">
                                {(item.overallScore ?? 0).toFixed(1)}đ
                              </span>
                            )}
                          </div>
                          {item.status === 'processed' && item.verdict && (
                            <VerdictBadge verdict={item.verdict} compact />
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
