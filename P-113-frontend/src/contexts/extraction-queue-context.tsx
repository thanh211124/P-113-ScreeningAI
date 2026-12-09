import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { getErrorMessage } from '@/api/api-error'
import { getExtractionBatchStatus, uploadResumesBatch } from '@/api/screenings'
import { QUERY_KEYS } from '@/constants/query-keys'
import type { BatchContextMode, BatchUploadItemResult, ExtractionBatchState } from '@/types/api'

export interface TrackedExtractionBatch {
  localId: string
  batchId: string | null
  campaignId: string
  campaignTitle?: string
  status: ExtractionBatchState
  uploadPercent: number
  progressPercent: number
  totalFiles: number
  queuedCount: number
  processingCount: number
  processedCount: number
  duplicateCount: number
  failedCount: number
  autoShortlistedCount: number
  items: BatchUploadItemResult[]
  errorMessage?: string | null
  createdAt: number
  hidden?: boolean
}

export interface EnqueueExtractionInput {
  campaignId: string
  files: File[]
  autoShortlist: boolean
  minShortlistScore: number
  batchContext?: string
  batchContextMode?: BatchContextMode
}

interface ExtractionQueueContextValue {
  batches: TrackedExtractionBatch[]
  isOpen: boolean
  isMinimized: boolean
  enqueueExtraction: (input: EnqueueExtractionInput) => void
  setMinimized: (minimized: boolean) => void
  dismissBatch: (localId: string) => void
  dismissAll: () => void
}

const ExtractionQueueContext = createContext<ExtractionQueueContextValue | null>(null)

const POLL_INTERVAL_MS = 1500
const TERMINAL_STATES: ExtractionBatchState[] = ['completed', 'completed_with_errors', 'failed']

function resolveEffectiveBatchStatus(
  status: ExtractionBatchState,
  totalFiles: number,
  queuedCount: number,
  processingCount: number,
  processedCount: number,
  duplicateCount: number,
  failedCount: number,
): ExtractionBatchState {
  if (
    (status === 'queued' || status === 'processing') &&
    totalFiles > 0 &&
    queuedCount === 0 &&
    processingCount === 0 &&
    processedCount + duplicateCount + failedCount >= totalFiles
  ) {
    if (processedCount === 0 && duplicateCount === 0 && failedCount > 0) return 'failed'
    if (failedCount > 0) return 'completed_with_errors'
    return 'completed'
  }
  return status
}

function isBatchActiveForPolling(batch: TrackedExtractionBatch): boolean {
  if (batch.status === 'uploading') return true
  if (TERMINAL_STATES.includes(batch.status)) return false
  const doneCount = batch.processedCount + batch.duplicateCount + batch.failedCount
  if (batch.totalFiles > 0 && batch.queuedCount === 0 && batch.processingCount === 0 && doneCount >= batch.totalFiles) {
    return false
  }
  return true
}

function shouldKeepBatch(batch: TrackedExtractionBatch): boolean {
  return !(batch.hidden && TERMINAL_STATES.includes(batch.status))
}

export function ExtractionQueueProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [batches, setBatches] = useState<TrackedExtractionBatch[]>([])
  const [isMinimized, setMinimized] = useState(false)
  const batchesRef = useRef<TrackedExtractionBatch[]>([])
  const notifiedDoneRef = useRef<Set<string>>(new Set())
  const lastProcessedCountRef = useRef<Record<string, number>>({})

  useEffect(() => {
    batchesRef.current = batches
  }, [batches])

  const refreshCampaignViews = useCallback(
    (campaignId: string, includeCampaignDetail = false) => {
      // Chỉ gửi HTTP request refetch cho view đang mở; danh sách tổng chỉ đánh dấu stale để không nghẽn kết nối trình duyệt.
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.screenings(campaignId), refetchType: 'active' })
      void queryClient.invalidateQueries({
        queryKey: QUERY_KEYS.campaign(campaignId),
        refetchType: includeCampaignDetail ? 'active' : 'none',
      })
      void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.campaigns, refetchType: 'none' })
    },
    [queryClient],
  )

  const enqueueExtraction = useCallback(
    ({ campaignId, files, autoShortlist, minShortlistScore, batchContext, batchContextMode }: EnqueueExtractionInput) => {
      if (files.length === 0) return

      const localId = `local-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      const initialItems: BatchUploadItemResult[] = files.map((f, idx) => ({
        id: `${localId}-${idx}`,
        filename: f.name,
        status: 'queued',
        stageLabel: 'Đang tải lên máy chủ...',
      }))

      const optimisticBatch: TrackedExtractionBatch = {
        localId,
        batchId: null,
        campaignId,
        status: 'uploading',
        uploadPercent: 5,
        progressPercent: 5,
        totalFiles: files.length,
        queuedCount: files.length,
        processingCount: 0,
        processedCount: 0,
        duplicateCount: 0,
        failedCount: 0,
        autoShortlistedCount: 0,
        items: initialItems,
        createdAt: Date.now(),
      }

      setBatches((prev) => [optimisticBatch, ...prev].slice(0, 8))
      setMinimized(false)

      void uploadResumesBatch(campaignId, files, {
        autoShortlist,
        minShortlistScore,
        batchContext,
        batchContextMode,
        onUploadProgress: (pct) => {
          setBatches((prev) =>
            prev.map((b) =>
              b.localId === localId && b.status === 'uploading'
                ? {
                    ...b,
                    uploadPercent: pct,
                    progressPercent: Math.max(5, Math.round(pct * 0.2)),
                  }
                : b,
            ),
          )
        },
      })
        .then((res) => {
          const normalizedStatus = resolveEffectiveBatchStatus(
            res.status,
            res.totalFiles,
            res.queuedCount,
            res.processingCount,
            res.processedCount,
            res.duplicateCount,
            res.failedCount,
          )
          setBatches((prev) =>
            prev
              .map((b) =>
                b.localId === localId
                  ? {
                      ...b,
                      batchId: res.batchId,
                      status: normalizedStatus,
                      uploadPercent: 100,
                      progressPercent: TERMINAL_STATES.includes(normalizedStatus) ? 100 : res.progressPercent,
                      totalFiles: res.totalFiles,
                      queuedCount: res.queuedCount,
                      processingCount: res.processingCount,
                      processedCount: res.processedCount,
                      duplicateCount: res.duplicateCount,
                      failedCount: res.failedCount,
                      autoShortlistedCount: res.autoShortlistedCount,
                      items: res.results,
                    }
                  : b,
              )
              .filter(shouldKeepBatch),
          )

          if (TERMINAL_STATES.includes(normalizedStatus)) {
            notifiedDoneRef.current.add(res.batchId)
            refreshCampaignViews(campaignId, true)
          }
        })
        .catch((err) => {
          const msg = getErrorMessage(err, 'Tải lên batch CV thất bại.')
          toast.error(msg)
          setBatches((prev) =>
            prev
              .map((b): TrackedExtractionBatch =>
                b.localId === localId
                  ? {
                      ...b,
                      status: 'failed',
                      progressPercent: 100,
                      failedCount: b.totalFiles,
                      queuedCount: 0,
                      errorMessage: msg,
                      items: b.items.map((it) => ({
                        ...it,
                        status: 'failed',
                        stageLabel: 'Lỗi tải lên',
                        errorMessage: msg,
                      })),
                    }
                  : b,
              )
              .filter(shouldKeepBatch),
          )
        })
    },
    [refreshCampaignViews],
  )

  // Polling nền cho tất cả batch đang queued hoặc processing
  const hasActiveRemoteBatch = batches.some(
    (b) => b.batchId !== null && (b.status === 'queued' || b.status === 'processing'),
  )

  useEffect(() => {
    if (!hasActiveRemoteBatch) return

    let cancelled = false
    let inFlight = false

    async function pollActiveBatches() {
      if (inFlight) return
      const active = batchesRef.current.filter(
        (b): b is TrackedExtractionBatch & { batchId: string } =>
          b.batchId !== null && (b.status === 'queued' || b.status === 'processing'),
      )
      if (active.length === 0) return

      inFlight = true
      try {
        const updates = await Promise.all(
          active.map(async (b) => {
            try {
              const fresh = await getExtractionBatchStatus(b.campaignId, b.batchId)
              return { localId: b.localId, campaignId: b.campaignId, fresh }
            } catch {
              return null
            }
          }),
        )

        if (cancelled) return

        const validUpdates = updates.filter((u): u is NonNullable<typeof u> => u !== null)
        if (validUpdates.length === 0) return

        const normalizedUpdates = validUpdates.map(({ localId, campaignId, fresh }) => {
          const normalizedStatus = resolveEffectiveBatchStatus(
            fresh.status,
            fresh.totalFiles,
            fresh.queuedCount,
            fresh.processingCount,
            fresh.processedCount,
            fresh.duplicateCount,
            fresh.failedCount,
          )
          return {
            localId,
            campaignId,
            fresh: {
              ...fresh,
              status: normalizedStatus,
              progressPercent: TERMINAL_STATES.includes(normalizedStatus) ? 100 : fresh.progressPercent,
            },
          }
        })

        setBatches((prev) =>
          prev
            .map((b) => {
              const match = normalizedUpdates.find((u) => u.localId === b.localId)
              if (!match) return b
              const { fresh } = match
              return {
                ...b,
                campaignTitle: fresh.campaignTitle || b.campaignTitle,
                status: fresh.status,
                progressPercent: fresh.progressPercent,
                totalFiles: fresh.totalFiles,
                queuedCount: fresh.queuedCount,
                processingCount: fresh.processingCount,
                processedCount: fresh.processedCount,
                duplicateCount: fresh.duplicateCount,
                failedCount: fresh.failedCount,
                autoShortlistedCount: fresh.autoShortlistedCount,
                items: fresh.items,
              }
            })
            .filter(shouldKeepBatch),
        )

        for (const { campaignId, fresh } of normalizedUpdates) {
          const prevProcessed = lastProcessedCountRef.current[fresh.batchId] ?? 0
          const hasNewProcessed = fresh.processedCount > prevProcessed
          const isNewlyTerminal =
            TERMINAL_STATES.includes(fresh.status) && !notifiedDoneRef.current.has(fresh.batchId)

          if (hasNewProcessed) {
            lastProcessedCountRef.current[fresh.batchId] = fresh.processedCount
          }

          // Chỉ gọi refresh đúng 1 lần duy nhất cho mỗi nhịp poll có thay đổi
          if (hasNewProcessed || isNewlyTerminal) {
            refreshCampaignViews(campaignId, isNewlyTerminal || (prevProcessed === 0 && hasNewProcessed))
          }

          if (isNewlyTerminal) {
            notifiedDoneRef.current.add(fresh.batchId)

            if (fresh.status === 'failed') {
              toast.error(`Trích xuất thất bại (${fresh.failedCount}/${fresh.totalFiles} file lỗi).`)
            } else {
              toast.success(
                `Hoàn tất trích xuất ${fresh.processedCount}/${fresh.totalFiles} CV` +
                  (fresh.autoShortlistedCount > 0 ? ` · ${fresh.autoShortlistedCount} đề xuất Shortlist` : ''),
              )
            }
          }
        }
      } finally {
        inFlight = false
      }
    }

    const timer = window.setInterval(() => {
      void pollActiveBatches()
    }, POLL_INTERVAL_MS)

    const quickTimer = window.setTimeout(() => {
      void pollActiveBatches()
    }, 500)

    return () => {
      cancelled = true
      window.clearInterval(timer)
      window.clearTimeout(quickTimer)
    }
  }, [hasActiveRemoteBatch, refreshCampaignViews])

  const dismissBatch = useCallback((localId: string) => {
    setBatches((prev) =>
      prev.flatMap((b) => {
        if (b.localId !== localId) return [b]
        return isBatchActiveForPolling(b) ? [{ ...b, hidden: true }] : []
      }),
    )
  }, [])

  const dismissAll = useCallback(() => {
    setBatches((prev) =>
      prev.flatMap((b) => (isBatchActiveForPolling(b) ? [{ ...b, hidden: true }] : [])),
    )
  }, [])

  const visibleBatches = batches.filter((b) => !b.hidden)

  return (
    <ExtractionQueueContext.Provider
      value={{
        batches: visibleBatches,
        isOpen: visibleBatches.length > 0,
        isMinimized,
        enqueueExtraction,
        setMinimized,
        dismissBatch,
        dismissAll,
      }}
    >
      {children}
    </ExtractionQueueContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export function useExtractionQueue() {
  const ctx = useContext(ExtractionQueueContext)
  if (!ctx) {
    throw new Error('useExtractionQueue must be used within ExtractionQueueProvider')
  }
  return ctx
}
