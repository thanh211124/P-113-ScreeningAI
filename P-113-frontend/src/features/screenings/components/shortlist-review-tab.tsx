import { lazy, Suspense, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import {
  AlertTriangle,
  ArrowUpDown,
  CheckCircle2,
  ClipboardCheck,
  Download,
  Eye,
  EyeOff,
  FileSpreadsheet,
  Filter,
  Mail,
  MoreHorizontal,
  RotateCcw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  ThumbsDown,
  Unlock,
  Users,
  X,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import DataPagination from '@/components/data-pagination'
import EmptyState from '@/components/empty-state'
import ErrorState from '@/components/error-state'
import BatchResumeUploadDialog from '@/features/screenings/components/batch-resume-upload-dialog'
import { getLocalInterviewDraft } from '@/features/interviews/local-draft-storage'
import HitlStatusBadge from '@/features/screenings/components/hitl-status-badge'
import VerdictBadge from '@/features/screenings/components/verdict-badge'

const BulkFinalDecisionDialog = lazy(() => import('@/features/screenings/components/bulk-final-decision-dialog'))
const EmailDraftModal = lazy(() => import('@/features/interviews/email-draft-modal'))
const ProposeReviewDialog = lazy(() => import('@/features/screenings/components/propose-review-dialog'))
const ShortlistDetailDialog = lazy(() => import('@/features/screenings/components/shortlist-detail-dialog'))
import {
  BATCH_CONTEXT_FILTER_LABELS,
  BATCH_CONTEXT_MODE_LABELS,
  WARNING_FLAG_META,
  formatScoreColor,
  getBatchContextBadgeMeta,
  maskFilenameForBlindMode,
} from '@/features/screenings/screening-labels'
import { getErrorMessage } from '@/api/api-error'
import { getScreeningDetail, getScreenings } from '@/api/screenings'
import { QUERY_KEYS } from '@/constants/query-keys'
import { ROUTES } from '@/constants/routes'
import { isAdmin, isHRManager } from '@/constants/roles'
import { useAuth } from '@/hooks/use-auth'
import { useDebounce } from '@/hooks/use-debounce'
import {
  useAutoShortlist,
  useBulkFinalDecisionScreenings,
  useBulkProposeScreenings,
  useExportScreenings,
  useProposeScreening,
  useScreenings,
  useSubmitFinalDecision,
} from '@/hooks/use-screenings'
import { cn } from '@/lib/utils'
import type { FinalDecisionFormInput, ProposeReviewFormInput } from '@/lib/validation'
import type {
  AIVerdict,
  BatchContextStatus,
  CampaignSummary,
  FinalGateDecision,
  ProposeAction,
  ScreeningFlagFilter,
  ScreeningListParams,
  ScreeningSortBy,
  ScreeningSummary,
} from '@/types/api'

const PAGE_SIZE = 15

export type PipelineStage = 'review' | 'approval' | 'shortlist' | 'rejected'

interface CampaignScreeningTabProps {
  campaign: CampaignSummary & { screeningCount?: number }
  stage?: PipelineStage
  initialStage?: PipelineStage
  onStageChange?: (stage: PipelineStage) => void
  showUploadAction?: boolean
}

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

const FLAG_FILTER_LABELS: Record<string, string> = {
  any: 'Có cờ cảnh báo',
  knockout_failed: 'Loại Vòng 1',
  date_overlap: 'Trùng timeline',
  employment_gap: 'Gap việc làm',
  salary_exceeded: 'Vượt ngân sách',
  pending_override: 'Chờ duyệt sửa điểm',
  certificate_issue: 'Chứng chỉ cần kiểm tra',
}

const VERDICT_FILTER_LABELS: Record<string, string> = {
  strong_match: 'Strong Match',
  potential_match: 'Potential Match',
  not_fit: 'Not Fit',
  uncertain: 'Uncertain',
}

export default function CampaignScreeningTab({
  campaign,
  stage: controlledStage,
  initialStage = 'review',
  onStageChange,
  showUploadAction = false,
}: CampaignScreeningTabProps) {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const canCheck = isHRManager(user?.role) || isAdmin(user?.role)

  // Pipeline rõ ràng theo vai trò:
  // - HR Manager / Admin: 1. Cần sàng lọc -> 2. Chờ HR duyệt -> 3. Pass vòng CV (Shortlist) -> 4. Đã loại
  // - Recruiter (Maker): 1. Cần sàng lọc -> 2. Chờ HR duyệt -> 3. Đã loại (không truy cập Shortlist đã chốt & Phỏng vấn)
  const [internalStage, setInternalStage] = useState<PipelineStage>(initialStage)
  const rawStage = controlledStage ?? internalStage
  const stage: PipelineStage = !canCheck && rawStage === 'shortlist' ? 'review' : rawStage

  // Chế độ Ẩn danh: Bắt buộc BẬT cho cả HR Manager & Recruiter trước khi hồ sơ được duyệt qua Shortlist;
  // Riêng tab Pass vòng CV (sau khi HR duyệt Shortlist) cho phép tắt Ẩn danh để mở PII & xem CV gốc PDF.
  const [blindOnShortlist, setBlindOnShortlist] = useState(false)

  // Bộ lọc gọn (Search + Popover nâng cao)
  const [search, setSearch] = useState('')
  const [verdictFilter, setVerdictFilter] = useState<string>('all')
  const [flagFilter, setFlagFilter] = useState<string>('all')
  const [batchContextFilter, setBatchContextFilter] = useState<string>('all')
  const [minScoreInput, setMinScoreInput] = useState<string>('')
  const [maxScoreInput, setMaxScoreInput] = useState<string>('')
  const [sortBy, setSortBy] = useState<ScreeningSortBy>('rank')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('asc')
  const [page, setPage] = useState(1)

  // Chọn nhiều dòng
  const [selectedIds, setSelectedIds] = useState<string[]>([])

  // Dialog states
  const [viewerScreeningId, setViewerScreeningId] = useState<string | null>(null)
  const [viewerInitialTab, setViewerInitialTab] = useState<'xai' | 'hitl' | 'history'>('xai')
  const [proposeModal, setProposeModal] = useState<{
    action: ProposeAction
    singleRow?: ScreeningSummary
  } | null>(null)
  const [quickApproveRow, setQuickApproveRow] = useState<ScreeningSummary | null>(null)
  const [finalModal, setFinalModal] = useState<{
    decision: FinalGateDecision
    singleRow?: ScreeningSummary
  } | null>(null)
  const [emailDraftRow, setEmailDraftRow] = useState<ScreeningSummary | null>(null)

  const debouncedSearch = useDebounce(search, 300)
  const archived = campaign.status === 'archived'

  const effectiveBlind = canCheck && stage === 'shortlist' ? blindOnShortlist : true

  const parsedMin = minScoreInput.trim() === '' ? undefined : Number(minScoreInput)
  const parsedMax = maxScoreInput.trim() === '' ? undefined : Number(maxScoreInput)
  const validMin =
    parsedMin !== undefined && Number.isFinite(parsedMin) ? Math.max(0, Math.min(100, parsedMin)) : undefined
  const validMax =
    parsedMax !== undefined && Number.isFinite(parsedMax) ? Math.max(0, Math.min(100, parsedMax)) : undefined

  const stageQueryFilter: Pick<ScreeningListParams, 'hitlQueue' | 'hitlStatus'> =
    stage === 'review'
      ? { hitlQueue: 'awaiting_maker' }
      : stage === 'approval'
        ? { hitlQueue: 'awaiting_checker' }
        : stage === 'shortlist'
          ? { hitlStatus: 'final_shortlisted' }
          : { hitlStatus: 'final_rejected' }

  const filterParams: ScreeningListParams = {
    ...stageQueryFilter,
    q: debouncedSearch.trim() || undefined,
    verdict: verdictFilter === 'all' ? undefined : (verdictFilter as AIVerdict),
    flagType: flagFilter === 'all' ? undefined : (flagFilter as ScreeningFlagFilter),
    batchContextStatus:
      batchContextFilter === 'all'
        ? undefined
        : (batchContextFilter as NonNullable<ScreeningListParams['batchContextStatus']>),
    minScore: validMin,
    maxScore: validMax,
    blindMode: effectiveBlind,
    sortBy,
    sortOrder,
  }

  const screeningsQuery = useScreenings(campaign.id, { ...filterParams, page, size: PAGE_SIZE })
  const autoShortlistMutation = useAutoShortlist(campaign.id)
  const exportMutation = useExportScreenings(campaign.id)
  const singleProposeMutation = useProposeScreening(campaign.id)
  const bulkProposeMutation = useBulkProposeScreenings(campaign.id)
  const singleFinalMutation = useSubmitFinalDecision(campaign.id)
  const bulkFinalMutation = useBulkFinalDecisionScreenings(campaign.id)

  const data = screeningsQuery.data
  const items = data?.items ?? []
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1
  const totalUnfiltered = data?.totalCount ?? campaign.screeningCount ?? 0

  const reviewCount = (data?.pendingReviewCount ?? 0) + (data?.returnedCount ?? 0)
  const approvalCount =
    data?.awaitingCheckerCount ?? (data?.proposedShortlistCount ?? 0) + (data?.proposedRejectCount ?? 0)
  const pendingOverrides = data?.pendingOverrideCount ?? 0
  const shortlistCount = data?.finalShortlistedCount ?? 0
  const rejectedCount = data?.finalRejectedCount ?? 0
  const passRatePct = totalUnfiltered > 0 ? Math.round((shortlistCount / totalUnfiltered) * 100) : 0

  const advancedFilterCount =
    (verdictFilter !== 'all' ? 1 : 0) +
    (flagFilter !== 'all' ? 1 : 0) +
    (batchContextFilter !== 'all' ? 1 : 0) +
    (validMin !== undefined || validMax !== undefined ? 1 : 0) +
    (sortBy !== 'rank' || sortOrder !== 'asc' ? 1 : 0)

  const hasActiveFilters = Boolean(debouncedSearch.trim() || advancedFilterCount > 0)

  const showSelection = !archived && (stage === 'review' || stage === 'approval' || canCheck)
  const pageIds = items.map((r) => r.id)
  const allPageSelected = pageIds.length > 0 && pageIds.every((id) => selectedIds.includes(id))

  function switchStage(next: PipelineStage) {
    setInternalStage(next)
    setPage(1)
    setSelectedIds([])
    onStageChange?.(next)
  }

  function prefetchBlindStage(nextStage: PipelineStage) {
    if (nextStage === 'shortlist' || nextStage === stage) return
    const nextFilter: Pick<ScreeningListParams, 'hitlQueue' | 'hitlStatus'> =
      nextStage === 'review'
        ? { hitlQueue: 'awaiting_maker' }
        : nextStage === 'approval'
          ? { hitlQueue: 'awaiting_checker' }
          : { hitlStatus: 'final_rejected' }
    const nextParams: ScreeningListParams = {
      ...nextFilter,
      q: debouncedSearch.trim() || undefined,
      verdict: verdictFilter === 'all' ? undefined : (verdictFilter as AIVerdict),
      flagType: flagFilter === 'all' ? undefined : (flagFilter as ScreeningFlagFilter),
      batchContextStatus:
        batchContextFilter === 'all'
          ? undefined
          : (batchContextFilter as NonNullable<ScreeningListParams['batchContextStatus']>),
      minScore: validMin,
      maxScore: validMax,
      blindMode: true,
      sortBy,
      sortOrder,
      page: 1,
      size: PAGE_SIZE,
    }
    void queryClient.prefetchQuery({
      queryKey: QUERY_KEYS.screeningList(campaign.id, nextParams),
      queryFn: () => getScreenings(campaign.id, nextParams),
    })
  }

  function prefetchCandidateViewer(screeningId: string) {
    void import('@/features/screenings/components/shortlist-detail-dialog')
    if (!effectiveBlind) return
    void queryClient.prefetchQuery({
      queryKey: [...QUERY_KEYS.screeningDetail(campaign.id, screeningId), 'blind'] as const,
      queryFn: () => getScreeningDetail(campaign.id, screeningId, false),
    })
  }

  function toggleRowSelection(id: string, checked: boolean) {
    setSelectedIds((prev) => (checked ? (prev.includes(id) ? prev : [...prev, id]) : prev.filter((x) => x !== id)))
  }

  function toggleSelectAllPage(checked: boolean) {
    if (checked) {
      setSelectedIds((prev) => Array.from(new Set([...prev, ...pageIds])))
    } else {
      setSelectedIds((prev) => prev.filter((id) => !pageIds.includes(id)))
    }
  }

  function resetAdvancedFilters() {
    setVerdictFilter('all')
    setFlagFilter('all')
    setBatchContextFilter('all')
    setMinScoreInput('')
    setMaxScoreInput('')
    setSortBy('rank')
    setSortOrder('asc')
    setPage(1)
  }

  function resetAllFilters() {
    setSearch('')
    resetAdvancedFilters()
  }

  function applyScorePreset(minVal: string, maxVal: string) {
    if (minScoreInput === minVal && maxScoreInput === maxVal) {
      setMinScoreInput('')
      setMaxScoreInput('')
    } else {
      setMinScoreInput(minVal)
      setMaxScoreInput(maxVal)
    }
    setPage(1)
  }

  function handleExport(format: 'xlsx' | 'csv') {
    exportMutation.mutate(
      { ...filterParams, format, blindMode: effectiveBlind },
      {
        onSuccess: ({ blob, filename }) => {
          triggerBlobDownload(blob, filename)
          toast.success(`Đã xuất file ${format.toUpperCase()} (${data?.total ?? 0} hồ sơ)`)
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể xuất file danh sách.')),
      },
    )
  }

  function handleRunAutoPropose() {
    autoShortlistMutation.mutate(
      { minScore: 80 },
      {
        onSuccess: (res) => {
          if (res.shortlistedCount > 0) {
            toast.success(`Đã đưa ${res.shortlistedCount} ứng viên (≥ ${res.minScore} điểm) sang Chờ HR duyệt.`, {
              action: {
                label: 'Xem Chờ HR duyệt',
                onClick: () => switchStage('approval'),
              },
            })
          } else {
            toast.info(`Không có hồ sơ chờ sơ duyệt nào đạt ngưỡng ≥ ${res.minScore} điểm.`)
          }
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể chạy gợi ý đề xuất.')),
      },
    )
  }

  function handleSubmitPropose(values: ProposeReviewFormInput) {
    if (!proposeModal) return
    if (proposeModal.singleRow) {
      const target = proposeModal.singleRow
      singleProposeMutation.mutate(
        { screeningId: target.id, input: { action: values.action, reason: values.reason || undefined } },
        {
          onSuccess: () => {
            toast.success(
              values.action === 'PROPOSE_SHORTLIST'
                ? `Đã đề xuất Shortlist cho ${target.maskedCode} → chuyển sang Chờ HR duyệt.`
                : `Đã đề xuất Loại cho ${target.maskedCode} → chuyển sang Chờ HR duyệt.`,
              {
                action:
                  stage !== 'approval'
                    ? { label: 'Xem Chờ HR duyệt', onClick: () => switchStage('approval') }
                    : undefined,
              },
            )
            setProposeModal(null)
          },
          onError: (err) => toast.error(getErrorMessage(err, 'Không thể sơ duyệt hồ sơ.')),
        },
      )
      return
    }

    bulkProposeMutation.mutate(
      { screeningIds: selectedIds, action: values.action, reason: values.reason || undefined },
      {
        onSuccess: (res) => {
          const failedDetails = res.results
            .filter((r) => r.status === 'failed')
            .slice(0, 2)
            .map((r) => r.errorMessage)
            .filter(Boolean)
            .join(' · ')
          toast.success(
            `Đã chuyển ${res.processedCount} hồ sơ sang Chờ HR duyệt${res.failedCount > 0 ? ` (${res.failedCount} bỏ qua: ${failedDetails || 'đã chốt'})` : ''
            }.`,
            {
              action:
                stage !== 'approval'
                  ? { label: 'Xem Chờ HR duyệt', onClick: () => switchStage('approval') }
                  : undefined,
            },
          )
          setSelectedIds([])
          setProposeModal(null)
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể sơ duyệt hàng loạt.')),
      },
    )
  }

  function handleConfirmQuickApprove() {
    if (!quickApproveRow) return
    const target = quickApproveRow
    singleFinalMutation.mutate(
      { screeningId: target.id, input: { decision: 'FINAL_SHORTLISTED' } },
      {
        onSuccess: () => {
          toast.success(`Đã chốt Shortlist cho ${target.maskedCode} và mở khoá thông tin liên hệ.`, {
            action: {
              label: 'Xem Shortlist đã chốt',
              onClick: () => switchStage('shortlist'),
            },
          })
          setQuickApproveRow(null)
        },
        onError: (err) => {
          setQuickApproveRow(null)
          toast.error(getErrorMessage(err, 'Không thể chốt Shortlist.'))
        },
      },
    )
  }

  function handleSubmitBulkFinal(values: FinalDecisionFormInput) {
    const targetStage: PipelineStage =
      values.decision === 'FINAL_SHORTLISTED'
        ? 'shortlist'
        : values.decision === 'FINAL_REJECTED'
          ? 'rejected'
          : 'review'
    const targetLabel =
      targetStage === 'shortlist'
        ? 'Shortlist đã chốt'
        : targetStage === 'rejected'
          ? 'Đã loại'
          : 'Cần sàng lọc'

    if (finalModal?.singleRow) {
      const target = finalModal.singleRow
      singleFinalMutation.mutate(
        { screeningId: target.id, input: { decision: values.decision, reason: values.reason || undefined } },
        {
          onSuccess: () => {
            toast.success(`Đã cập nhật ${target.maskedCode} → ${targetLabel}.`, {
              action:
                stage !== targetStage
                  ? { label: `Xem ${targetLabel}`, onClick: () => switchStage(targetStage) }
                  : undefined,
            })
            setFinalModal(null)
          },
          onError: (err) => toast.error(getErrorMessage(err, 'Không thể chốt phê duyệt.')),
        },
      )
      return
    }

    bulkFinalMutation.mutate(
      { screeningIds: selectedIds, decision: values.decision, reason: values.reason || undefined },
      {
        onSuccess: (res) => {
          const failedDetails = res.results
            .filter((r) => r.status === 'failed')
            .slice(0, 2)
            .map((r) => r.errorMessage)
            .filter(Boolean)
            .join(' · ')
          toast.success(
            `Đã cập nhật ${res.processedCount} hồ sơ → ${targetLabel}${res.failedCount > 0 ? ` (${res.failedCount} bỏ qua: ${failedDetails || 'cần duyệt sửa điểm trước'})` : ''
            }.`,
            {
              action:
                stage !== targetStage
                  ? { label: `Xem ${targetLabel}`, onClick: () => switchStage(targetStage) }
                  : undefined,
            },
          )
          setSelectedIds([])
          setFinalModal(null)
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể chốt phê duyệt hàng loạt.')),
      },
    )
  }

  function openViewer(id: string, tab: 'xai' | 'hitl' | 'history' = 'xai') {
    setViewerInitialTab(tab)
    setViewerScreeningId(id)
  }

  const pipelineTabs: Array<{
    key: PipelineStage
    step: string
    label: string
    count: number
    accent?: 'sky' | 'emerald' | 'neutral'
    extraBadge?: string
  }> = [
      {
        key: 'review',
        step: '1',
        label: 'Cần sàng lọc',
        count: reviewCount,
        extraBadge: (data?.returnedCount ?? 0) > 0 ? `${data?.returnedCount} trả lại` : undefined,
      },
      {
        key: 'approval',
        step: '2',
        label: 'Chờ HR duyệt',
        count: approvalCount,
        accent: 'sky',
        extraBadge: pendingOverrides > 0 ? `${pendingOverrides} sửa điểm` : undefined,
      },
      ...(canCheck
        ? [
          {
            key: 'shortlist' as const,
            step: '3',
            label: 'Pass vòng CV',
            count: shortlistCount,
            accent: 'emerald' as const,
            extraBadge: shortlistCount > 0 ? 'Sẵn sàng phỏng vấn' : undefined,
          },
        ]
        : []),
      {
        key: 'rejected',
        step: canCheck ? '4' : '3',
        label: 'Đã loại',
        count: rejectedCount,
        accent: 'neutral',
      },
    ]

  // Trường hợp đợt chưa có bất kỳ CV nào
  if (!screeningsQuery.isLoading && !screeningsQuery.isError && totalUnfiltered === 0) {
    return (
      <div className="rounded-lg border bg-card p-8">
        <EmptyState
          icon={<Users className="size-6" />}
          title="Đợt tuyển dụng này chưa có hồ sơ CV nào"
          description="Tải lên nhiều file PDF/DOCX hoặc 1 file .zip để AI tự động ẩn danh, chấm điểm 3 trụ cột và xếp hạng."
        />
        {!archived && (
          <div className="mt-4 flex justify-center">
            <BatchResumeUploadDialog campaignId={campaign.id} triggerLabel="Tải lên lô CV đầu tiên" />
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {/* Dải tổng quan nhanh: ai đã Pass vòng CV */}
      {totalUnfiltered > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-card px-4 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-700 dark:text-emerald-400">
              <CheckCircle2 className="size-4" />
              Pass vòng CV: {shortlistCount} / {totalUnfiltered} ứng viên ({passRatePct}%)
            </span>
            <div className="hidden h-2 w-28 overflow-hidden rounded-full bg-muted sm:block">
              <div
                className="h-full bg-emerald-500 transition-all"
                style={{ width: `${Math.min(100, passRatePct)}%` }}
              />
            </div>
            <span className="text-muted-foreground">
              {reviewCount} cần sàng lọc · {approvalCount} chờ HR duyệt · {rejectedCount} đã loại
            </span>
          </div>
          {canCheck && stage !== 'shortlist' && shortlistCount > 0 && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-7 border-emerald-200 px-2.5 text-xs text-emerald-700 hover:bg-emerald-50 dark:border-emerald-900 dark:text-emerald-300 dark:hover:bg-emerald-950/40"
              onClick={() => switchStage('shortlist')}
            >
              Xem {shortlistCount} người đã Pass CV
            </Button>
          )}
        </div>
      )}

      {/* 1. Thanh Pipeline phân loại theo vai trò */}
      <div
        role="tablist"
        aria-label="Các bước phân loại hồ sơ"
        className={cn('grid grid-cols-2 gap-2', canCheck ? 'lg:grid-cols-4' : 'lg:grid-cols-3')}
      >
        {pipelineTabs.map((tab) => {
          const active = stage === tab.key
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={active}
              onMouseEnter={() => prefetchBlindStage(tab.key)}
              onFocus={() => prefetchBlindStage(tab.key)}
              onClick={() => switchStage(tab.key)}
              className={cn(
                'flex items-center justify-between gap-2 rounded-lg border px-3.5 py-2.5 text-left transition-all',
                active
                  ? tab.accent === 'emerald'
                    ? 'border-emerald-500 bg-emerald-50/70 shadow-xs dark:border-emerald-700 dark:bg-emerald-950/35'
                    : tab.accent === 'sky'
                      ? 'border-sky-500 bg-sky-50/70 shadow-xs dark:border-sky-700 dark:bg-sky-950/35'
                      : 'border-primary bg-primary/5 shadow-xs'
                  : 'bg-card hover:border-muted-foreground/30 hover:bg-muted/30',
              )}
            >
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span
                    className={cn(
                      'inline-flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold',
                      active
                        ? tab.accent === 'emerald'
                          ? 'bg-emerald-600 text-primary-foreground'
                          : tab.accent === 'sky'
                            ? 'bg-sky-600 text-primary-foreground'
                            : 'bg-primary text-primary-foreground'
                        : 'bg-muted text-muted-foreground',
                    )}
                  >
                    {tab.step}
                  </span>
                  <span className="truncate text-sm font-medium">{tab.label}</span>
                </div>
                {tab.extraBadge && (
                  <div
                    className={cn(
                      'mt-1 pl-6 text-[11px] font-medium',
                      tab.accent === 'emerald'
                        ? 'text-emerald-700 dark:text-emerald-400'
                        : 'text-amber-700 dark:text-amber-400',
                    )}
                  >
                    {tab.extraBadge}
                  </div>
                )}
              </div>
              <Badge
                variant={active ? 'default' : 'secondary'}
                className={cn(
                  'shrink-0 font-mono text-xs tabular-nums',
                  active &&
                  tab.accent === 'emerald' &&
                  'bg-emerald-600 text-primary-foreground hover:bg-emerald-600',
                  active && tab.accent === 'sky' && 'bg-sky-600 text-primary-foreground hover:bg-sky-600',
                )}
              >
                {tab.count}
              </Badge>
            </button>
          )
        })}
      </div>

      {/* 2. Dải ngữ cảnh gọn cho Tab 1 (thông báo trả lại), Tab 2 (Chờ HR duyệt) hoặc Tab 3 (Pass vòng CV) */}
      {stage === 'review' && (data?.returnedCount ?? 0) > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50/70 px-4 py-2.5 text-xs dark:border-amber-900 dark:bg-amber-950/30">
          <div className="flex items-center gap-2 text-amber-900 dark:text-amber-200">
            <RotateCcw className="size-4 shrink-0 text-amber-600 dark:text-amber-400" />
            <span>
              <strong>Thông báo từ HR Manager (Checker):</strong> Có{' '}
              <strong>{data?.returnedCount} hồ sơ</strong> được trả lại yêu cầu Recruiter kiểm chứng bổ sung trước khi
              trình duyệt lại.
            </span>
          </div>
        </div>
      )}

      {stage === 'shortlist' && shortlistCount > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50/60 px-4 py-3 dark:border-emerald-900 dark:bg-emerald-950/25">
          <div className="flex items-start gap-2.5 text-xs">
            <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
            <div>
              <p className="font-semibold text-emerald-900 dark:text-emerald-200">
                Danh sách {shortlistCount} ứng viên đã Pass vòng CV — Sẵn sàng tạo câu hỏi phỏng vấn theo từng người
              </p>
              <p className="text-emerald-800/80 dark:text-emerald-300/80">
                Mỗi hồ sơ đã mở khoá PII và tóm tắt rõ điểm mạnh khớp JD + lỗ hổng cần hỏi sâu. Xuất Excel/CSV để
                chuyển sang vòng phỏng vấn.
              </p>
            </div>
          </div>
          <Button
            type="button"
            size="sm"
            className="h-8 bg-emerald-600 text-xs text-primary-foreground hover:bg-emerald-700"
            disabled={exportMutation.isPending}
            onClick={() => handleExport('xlsx')}
          >
            {exportMutation.isPending ? (
              <Spinner className="mr-1.5 size-3.5" />
            ) : (
              <FileSpreadsheet className="mr-1.5 size-3.5" />
            )}
            Xuất Excel danh sách Pass CV
          </Button>
        </div>
      )}

      {stage === 'approval' && canCheck && (approvalCount > 0 || pendingOverrides > 0) && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-sky-200 bg-sky-50/60 px-4 py-2.5 text-xs dark:border-sky-900 dark:bg-sky-950/25">
          <div className="flex items-center gap-2 text-sky-900 dark:text-sky-200">
            <ClipboardCheck className="size-4 shrink-0 text-sky-600 dark:text-sky-400" />
            <span>
              <strong>Hàng đợi HR Manager:</strong> Kiểm tra đề xuất của Recruiter và bấm{' '}
              <strong>Chốt Shortlist</strong> để mở khoá thông tin liên hệ và đưa ứng viên vào danh sách phỏng vấn.
            </span>
          </div>
          {pendingOverrides > 0 && (
            <Button
              type="button"
              size="sm"
              variant={flagFilter === 'pending_override' ? 'default' : 'outline'}
              className="h-7 text-xs"
              onClick={() => {
                setFlagFilter((prev) => (prev === 'pending_override' ? 'all' : 'pending_override'))
                setPage(1)
              }}
            >
              <SlidersHorizontal className="mr-1 size-3" /> Lọc sửa điểm ({pendingOverrides})
            </Button>
          )}
        </div>
      )}

      {/* 3. Thanh công cụ 1 dòng duy nhất: Tìm kiếm + Bộ lọc Popover + Blind Mode + Xuất file */}
      <div className="space-y-2.5 rounded-lg border bg-card p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-1 flex-wrap items-center gap-2">
            <div className="relative min-w-[210px] max-w-sm flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted-foreground" />
              <Input
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setPage(1)
                }}
                placeholder={
                  stage === 'shortlist' && !effectiveBlind
                    ? 'Tìm tên, email hoặc mã CAND...'
                    : effectiveBlind
                      ? 'Tìm theo mã ẩn danh (CAND-...)...'
                      : 'Tìm theo mã CAND hoặc tên file...'
                }
                className="h-9 pl-8 text-sm"
              />
            </div>

            {/* Popover Bộ lọc nâng cao (giấu gọn mọi filter phụ) */}
            <Popover>
              <PopoverTrigger asChild>
                <Button type="button" variant="outline" size="sm" className="h-9 gap-1.5 text-xs">
                  <Filter className="size-3.5" />
                  Bộ lọc
                  {advancedFilterCount > 0 && (
                    <Badge variant="default" className="ml-0.5 h-4 px-1.5 font-mono text-[10px]">
                      {advancedFilterCount}
                    </Badge>
                  )}
                </Button>
              </PopoverTrigger>
              <PopoverContent align="start" className="w-80 space-y-4 p-4">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold">Bộ lọc & Sắp xếp</span>
                  {advancedFilterCount > 0 && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="h-7 px-2 text-xs text-muted-foreground"
                      onClick={resetAdvancedFilters}
                    >
                      Đặt lại
                    </Button>
                  )}
                </div>

                {/* Khoảng điểm + Preset */}
                <div className="space-y-2">
                  <Label className="text-xs">Khoảng điểm tổng (0 – 100)</Label>
                  <div className="flex items-center gap-2">
                    <Input
                      type="number"
                      min={0}
                      max={100}
                      placeholder="Từ"
                      value={minScoreInput}
                      onChange={(e) => {
                        setMinScoreInput(e.target.value)
                        setPage(1)
                      }}
                      className="h-8 text-xs"
                    />
                    <span className="text-xs text-muted-foreground">–</span>
                    <Input
                      type="number"
                      min={0}
                      max={100}
                      placeholder="Đến"
                      value={maxScoreInput}
                      onChange={(e) => {
                        setMaxScoreInput(e.target.value)
                        setPage(1)
                      }}
                      className="h-8 text-xs"
                    />
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {[
                      { label: '≥ 80', min: '80', max: '' },
                      { label: '65 – 79', min: '65', max: '79.9' },
                      { label: '< 65', min: '0', max: '64.9' },
                    ].map((preset) => {
                      const active = minScoreInput === preset.min && maxScoreInput === preset.max
                      return (
                        <Button
                          key={preset.label}
                          type="button"
                          size="sm"
                          variant={active ? 'default' : 'outline'}
                          className="h-6 px-2 text-[11px]"
                          onClick={() => applyScorePreset(preset.min, preset.max)}
                        >
                          {preset.label}
                        </Button>
                      )
                    })}
                  </div>
                </div>

                {/* Cờ cảnh báo */}
                <div className="space-y-1.5">
                  <Label className="text-xs">Cờ cảnh báo</Label>
                  <Select
                    value={flagFilter}
                    onValueChange={(v) => {
                      setFlagFilter(v)
                      setPage(1)
                    }}
                  >
                    <SelectTrigger className="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">Tất cả cờ</SelectItem>
                      <SelectItem value="any">Có bất kỳ cờ nào</SelectItem>
                      <SelectItem value="knockout_failed">Loại Vòng 1 (Hard Gate)</SelectItem>
                      <SelectItem value="date_overlap">Trùng timeline</SelectItem>
                      <SelectItem value="employment_gap">Gap việc làm</SelectItem>
                      <SelectItem value="salary_exceeded">Vượt ngân sách</SelectItem>
                      <SelectItem value="pending_override">Chờ duyệt sửa điểm</SelectItem>
                      <SelectItem value="certificate_issue">Chứng chỉ cần kiểm tra</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                {/* Kết luận AI */}
                <div className="space-y-1.5">
                  <Label className="text-xs">Kết luận AI</Label>
                  <Select
                    value={verdictFilter}
                    onValueChange={(v) => {
                      setVerdictFilter(v)
                      setPage(1)
                    }}
                  >
                    <SelectTrigger className="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">Tất cả</SelectItem>
                      <SelectItem value="strong_match">Strong Match</SelectItem>
                      <SelectItem value="potential_match">Potential Match</SelectItem>
                      <SelectItem value="not_fit">Not Fit</SelectItem>
                      <SelectItem value="uncertain">Uncertain</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                {/* Điều kiện lô CV (Batch Context) */}
                <div className="space-y-1.5">
                  <Label className="text-xs">Điều kiện lô CV (Batch Context)</Label>
                  <Select
                    value={batchContextFilter}
                    onValueChange={(v) => {
                      setBatchContextFilter(v)
                      setPage(1)
                    }}
                  >
                    <SelectTrigger className="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">Tất cả</SelectItem>
                      <SelectItem value="matched">Đạt điều kiện batch</SelectItem>
                      <SelectItem value="unmatched">Chưa đạt điều kiện batch</SelectItem>
                      <SelectItem value="unverified">Chưa xác minh (Fallback)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <Separator />

                {/* Sắp xếp */}
                <div className="space-y-1.5">
                  <Label className="flex items-center gap-1 text-xs">
                    <ArrowUpDown className="size-3" /> Sắp xếp theo
                  </Label>
                  <Select
                    value={`${sortBy}:${sortOrder}`}
                    onValueChange={(val) => {
                      const [field, dir] = val.split(':') as [ScreeningSortBy, 'asc' | 'desc']
                      setSortBy(field)
                      setSortOrder(dir)
                      setPage(1)
                    }}
                  >
                    <SelectTrigger className="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="rank:asc">Thứ hạng (#1 → N)</SelectItem>
                      <SelectItem value="overall_score:desc">Tổng điểm cao nhất</SelectItem>
                      <SelectItem value="skill_score:desc">Kỹ năng cao nhất</SelectItem>
                      <SelectItem value="experience_score:desc">Kinh nghiệm cao nhất</SelectItem>
                      <SelectItem value="education_score:desc">Học vấn cao nhất</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </PopoverContent>
            </Popover>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {showUploadAction && !archived && (
              <BatchResumeUploadDialog
                campaignId={campaign.id}
                disabled={archived}
                triggerLabel="Tải lên CV"
              />
            )}
            {/* Gợi ý đề xuất nhanh trên Tab 1 */}
            {stage === 'review' && !archived && reviewCount > 0 && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-9 text-xs"
                disabled={autoShortlistMutation.isPending}
                onClick={handleRunAutoPropose}
                title="Đưa nhanh các hồ sơ đạt Vòng 1 & điểm ≥ 80 sang Chờ HR duyệt"
              >
                {autoShortlistMutation.isPending ? (
                  <Spinner className="mr-1.5 size-3.5" />
                ) : (
                  <Sparkles className="mr-1.5 size-3.5 text-primary" />
                )}
                Gợi ý đề xuất (≥ 80)
              </Button>
            )}

            {/* Nút Ẩn danh thống nhất trên mọi tab */}
            <label
              className={cn(
                'flex h-9 items-center gap-2 rounded-md border px-2.5 text-xs',
                effectiveBlind
                  ? 'border-emerald-200 bg-emerald-50/70 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300'
                  : 'bg-background text-foreground',
              )}
              title={
                stage === 'shortlist'
                  ? 'Bật/tắt chế độ Ẩn danh (Tắt Ẩn danh để cho phép xem PII và bản gốc PDF)'
                  : 'Trước khi HR Manager duyệt qua Shortlist, cả HR Manager và Recruiter chỉ được xem ở chế độ Ẩn danh'
              }
            >
              {effectiveBlind ? (
                <EyeOff className="size-3.5 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <Unlock className="size-3.5 text-emerald-600 dark:text-emerald-400" />
              )}
              <span className="font-medium">Ẩn danh</span>
              <Switch
                checked={effectiveBlind}
                disabled={stage !== 'shortlist'}
                onCheckedChange={(checked) => {
                  if (stage === 'shortlist') {
                    setBlindOnShortlist(checked)
                  }
                }}
                aria-label="Bật/tắt chế độ Ẩn danh"
              />
            </label>

            {/* Xuất Excel / CSV */}
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-9 text-xs"
                  disabled={exportMutation.isPending || (data?.total ?? 0) === 0}
                >
                  {exportMutation.isPending ? (
                    <Spinner className="mr-1.5 size-3.5" />
                  ) : (
                    <Download className="mr-1.5 size-3.5" />
                  )}
                  Xuất file
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuLabel className="text-xs">
                  Xuất mục hiện tại ({data?.total ?? 0} hồ sơ)
                </DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={() => handleExport('xlsx')}>
                  <FileSpreadsheet className="size-4 text-emerald-600" /> Xuất Excel (.xlsx)
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => handleExport('csv')}>
                  <Download className="size-4 text-sky-600" /> Xuất CSV (.csv · UTF-8)
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>

        {/* Chip hiển thị các bộ lọc đang bật (chỉ hiện khi có filter) */}
        {advancedFilterCount > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 border-t pt-2.5 text-xs">
            <span className="text-muted-foreground">Đang lọc:</span>
            {(validMin !== undefined || validMax !== undefined) && (
              <Badge variant="secondary" className="gap-1 font-normal">
                Điểm: {validMin ?? 0} – {validMax ?? 100}
                <button
                  type="button"
                  onClick={() => {
                    setMinScoreInput('')
                    setMaxScoreInput('')
                    setPage(1)
                  }}
                  aria-label="Xoá lọc điểm"
                >
                  <X className="size-3" />
                </button>
              </Badge>
            )}
            {flagFilter !== 'all' && (
              <Badge variant="secondary" className="gap-1 font-normal">
                Cờ: {FLAG_FILTER_LABELS[flagFilter] ?? flagFilter}
                <button
                  type="button"
                  onClick={() => {
                    setFlagFilter('all')
                    setPage(1)
                  }}
                  aria-label="Xoá lọc cờ"
                >
                  <X className="size-3" />
                </button>
              </Badge>
            )}
            {verdictFilter !== 'all' && (
              <Badge variant="secondary" className="gap-1 font-normal">
                AI: {VERDICT_FILTER_LABELS[verdictFilter] ?? verdictFilter}
                <button
                  type="button"
                  onClick={() => {
                    setVerdictFilter('all')
                    setPage(1)
                  }}
                  aria-label="Xoá lọc AI"
                >
                  <X className="size-3" />
                </button>
              </Badge>
            )}
            {batchContextFilter !== 'all' && (
              <Badge variant="secondary" className="gap-1 font-normal">
                Batch: {BATCH_CONTEXT_FILTER_LABELS[batchContextFilter as BatchContextStatus] ?? batchContextFilter}
                <button
                  type="button"
                  onClick={() => {
                    setBatchContextFilter('all')
                    setPage(1)
                  }}
                  aria-label="Xoá lọc điều kiện batch"
                >
                  <X className="size-3" />
                </button>
              </Badge>
            )}
            {(sortBy !== 'rank' || sortOrder !== 'asc') && (
              <Badge variant="secondary" className="gap-1 font-normal">
                Sắp xếp: {sortBy}
                <button
                  type="button"
                  onClick={() => {
                    setSortBy('rank')
                    setSortOrder('asc')
                    setPage(1)
                  }}
                  aria-label="Đặt lại sắp xếp"
                >
                  <X className="size-3" />
                </button>
              </Badge>
            )}
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-6 px-2 text-xs text-muted-foreground"
              onClick={resetAllFilters}
            >
              Xoá tất cả
            </Button>
          </div>
        )}

        {/* Thanh thao tác hàng loạt (chỉ hiện khi tích chọn checkbox, chỉ hiện nút phù hợp tab hiện tại) */}
        {selectedIds.length > 0 && showSelection && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-primary/40 bg-primary/5 px-3 py-2 text-xs">
            <div className="flex items-center gap-2">
              <Badge variant="default" className="font-mono">
                Đã chọn {selectedIds.length}
              </Badge>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-xs"
                onClick={() => setSelectedIds([])}
              >
                Bỏ chọn
              </Button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {!canCheck && (stage === 'review' || stage === 'approval') && (
                <>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="h-8 text-xs"
                    onClick={() => setProposeModal({ action: 'PROPOSE_SHORTLIST' })}
                  >
                    <Send className="mr-1.5 size-3.5 text-sky-600" /> Đề xuất Shortlist
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="h-8 text-xs"
                    onClick={() => setProposeModal({ action: 'PROPOSE_REJECT' })}
                  >
                    <ThumbsDown className="mr-1.5 size-3.5 text-orange-600" /> Đề xuất Loại
                  </Button>
                </>
              )}

              {canCheck && (stage === 'review' || stage === 'approval') && (
                <>
                  <Button
                    type="button"
                    size="sm"
                    className="h-8 bg-emerald-600 text-xs text-primary-foreground hover:bg-emerald-700"
                    onClick={() => setFinalModal({ decision: 'FINAL_SHORTLISTED' })}
                  >
                    <CheckCircle2 className="mr-1.5 size-3.5" /> Chốt Shortlist
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    className="h-8 text-xs"
                    onClick={() => setFinalModal({ decision: 'FINAL_REJECTED' })}
                  >
                    <XCircle className="mr-1.5 size-3.5" /> Chốt Loại
                  </Button>
                </>
              )}

              {canCheck && stage !== 'review' && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  className="h-8 text-xs"
                  onClick={() => setFinalModal({ decision: 'RETURN_TO_PENDING' })}
                >
                  <RotateCcw className="mr-1.5 size-3.5" /> Trả lại sơ duyệt
                </Button>
              )}
            </div>
          </div>
        )}
      </div>

      {/* 4. Bảng danh sách 6 cột gọn thoáng, thích ứng đúng từng bước */}
      {screeningsQuery.isLoading ? (
        <div className="space-y-2 rounded-lg border bg-card p-4">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      ) : screeningsQuery.isError ? (
        <ErrorState
          message={getErrorMessage(screeningsQuery.error, 'Không tải được danh sách ứng viên.')}
          onRetry={() => void screeningsQuery.refetch()}
        />
      ) : !data || items.length === 0 ? (
        <div className="rounded-lg border bg-card p-8">
          <EmptyState
            icon={
              stage === 'shortlist' ? (
                <CheckCircle2 className="size-6 text-emerald-600" />
              ) : stage === 'approval' ? (
                <ClipboardCheck className="size-6 text-sky-600" />
              ) : (
                <Users className="size-6" />
              )
            }
            title={
              hasActiveFilters
                ? 'Không có hồ sơ khớp bộ lọc'
                : stage === 'review'
                  ? 'Tất cả hồ sơ đã được sơ duyệt'
                  : stage === 'approval'
                    ? 'Chưa có hồ sơ nào chờ HR duyệt'
                    : stage === 'shortlist'
                      ? 'Chưa có ứng viên nào trong Shortlist đã chốt'
                      : 'Chưa có hồ sơ nào bị loại'
            }
            description={
              hasActiveFilters
                ? 'Thử xoá bớt bộ lọc để xem toàn bộ hồ sơ ở mục này.'
                : stage === 'review'
                  ? 'Bạn có thể chuyển sang mục Chờ HR duyệt hoặc Shortlist đã chốt để theo dõi kết quả.'
                  : stage === 'approval'
                    ? 'Khi Recruiter bấm Đề xuất Shortlist / Loại hoặc gửi sửa điểm, hồ sơ sẽ xuất hiện tại đây.'
                    : stage === 'shortlist'
                      ? 'Sau khi HR Manager bấm Chốt Shortlist, danh sách ứng viên qua vòng CV kèm thông tin liên hệ sẽ hiện ở đây.'
                      : 'Các hồ sơ bị HR Manager chốt Loại sẽ được lưu trữ tại đây.'
            }
          />
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {hasActiveFilters ? (
              <Button type="button" variant="outline" size="sm" onClick={resetAllFilters}>
                Xoá bộ lọc
              </Button>
            ) : stage === 'shortlist' && approvalCount > 0 ? (
              <Button type="button" size="sm" onClick={() => switchStage('approval')}>
                Xem {approvalCount} hồ sơ Chờ HR duyệt
              </Button>
            ) : stage !== 'review' && reviewCount > 0 ? (
              <Button type="button" variant="outline" size="sm" onClick={() => switchStage('review')}>
                Xem {reviewCount} hồ sơ Cần sàng lọc
              </Button>
            ) : stage === 'review' && approvalCount > 0 ? (
              <Button type="button" size="sm" onClick={() => switchStage('approval')}>
                Xem {approvalCount} hồ sơ Chờ HR duyệt
              </Button>
            ) : stage === 'review' && shortlistCount > 0 ? (
              <Button type="button" size="sm" onClick={() => switchStage('shortlist')}>
                Xem {shortlistCount} ứng viên Shortlist đã chốt
              </Button>
            ) : null}
          </div>
        </div>
      ) : (
        <div className={cn('space-y-3 transition-opacity', screeningsQuery.isFetching && 'opacity-75')}>
          {stage === 'shortlist' ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-baseline justify-between gap-2 px-1">
                <div className="flex items-center gap-2.5">
                  {showSelection && (
                    <Checkbox
                      checked={allPageSelected}
                      onCheckedChange={toggleSelectAllPage}
                      aria-label="Chọn tất cả hồ sơ trang này"
                    />
                  )}
                  <h3 className="text-lg font-bold tracking-tight text-foreground">
                    {!effectiveBlind ? 'Ứng viên đã qua vòng CV' : 'Ứng viên (Ẩn danh)'}
                  </h3>
                </div>
                <span className="text-xs font-medium text-muted-foreground">{data.total} ứng viên</span>
              </div>

              <div className="space-y-3">
                {items.map((row) => {
                  const isChecked = selectedIds.includes(row.id)
                  const unlockedPii = !effectiveBlind ? row.candidatePii : null
                  const warningFlags = row.warningFlags ?? []
                  const matchedSkills = row.matchedMandatorySkills ?? []
                  const missingSkills = row.missingMandatorySkills ?? []
                  const shownFilename = effectiveBlind
                    ? maskFilenameForBlindMode(row.maskedCode, row.originalFilename)
                    : row.originalFilename
                  const subtitleParts = [
                    row.currentTitle,
                    (row.totalExperienceYears ?? 0) > 0 ? `${row.totalExperienceYears} năm kinh nghiệm` : null,
                    unlockedPii?.email ?? null,
                    unlockedPii?.phone ?? null,
                  ].filter(Boolean)
                  const ringColor =
                    row.overallScore >= 80
                      ? 'border-[#0E7C5A]'
                      : row.overallScore >= 60
                        ? 'border-[#E7A33A]'
                        : 'border-rose-500'

                  const pillars = [
                    { label: 'Kỹ năng', full: 'Điểm kỹ năng', val: row.skillScore },
                    { label: 'Kinh nghiệm', full: 'Điểm kinh nghiệm', val: row.experienceScore },
                    { label: 'Học vấn', full: 'Điểm học vấn', val: row.educationScore },
                    { label: 'Ngôn ngữ', full: 'Điểm lĩnh vực & ngôn ngữ', val: row.domainScore },
                  ]

                  const localDraft = getLocalInterviewDraft(row.id)
                  const draftStatus = localDraft?.status ?? row.emailDraftStatus
                  const draftStartUtc = localDraft?.startUtc ?? row.interviewStartUtc
                  const invitedLabel = (() => {
                    if (draftStatus !== 'sent' || !draftStartUtc) return null
                    const dt = new Date(draftStartUtc)
                    if (Number.isNaN(dt.getTime())) return 'Đã mời'
                    const gmt7 = new Date(dt.getTime() + 7 * 3600 * 1000)
                    const weekdays = ['Chủ Nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy']
                    const wd = weekdays[gmt7.getUTCDay()] ?? ''
                    const dd = String(gmt7.getUTCDate()).padStart(2, '0')
                    const mm = String(gmt7.getUTCMonth() + 1).padStart(2, '0')
                    const hh = String(gmt7.getUTCHours()).padStart(2, '0')
                    const mi = String(gmt7.getUTCMinutes()).padStart(2, '0')
                    return `Đã mời · ${wd} ${dd}/${mm} ${hh}:${mi}`
                  })()

                  return (
                    <div
                      key={row.id}
                      onClick={() => openViewer(row.id, 'xai')}
                      className={cn(
                        'cursor-pointer rounded-2xl border bg-card p-5 transition-colors hover:bg-muted/20',
                        isChecked && 'border-primary/50 bg-primary/5',
                      )}
                    >
                      <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:gap-6">
                        <div className="flex items-center gap-4">
                          {showSelection && (
                            <div onClick={(e) => e.stopPropagation()}>
                              <Checkbox
                                checked={isChecked}
                                onCheckedChange={(checked) => toggleRowSelection(row.id, checked)}
                                aria-label={`Chọn ${row.maskedCode}`}
                              />
                            </div>
                          )}
                          <div
                            className={cn(
                              'flex size-[76px] shrink-0 flex-col items-center justify-center rounded-full border-[6px]',
                              ringColor,
                            )}
                          >
                            <span className="text-2xl leading-none font-bold tabular-nums text-foreground">
                              {row.overallScore.toFixed(1)}
                            </span>
                            <span className="mt-0.5 text-[11px] text-muted-foreground">/100</span>
                          </div>
                        </div>

                        <div className="min-w-0 flex-1 space-y-2">
                          <div className="flex flex-wrap items-center gap-2.5">
                            <span className="text-[17px] font-bold text-foreground">
                              {unlockedPii ? unlockedPii.fullName : row.maskedCode}
                            </span>
                            <Badge className="rounded-md bg-[#0E7C5A] px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-[#0E7C5A]">
                              PASS CV
                            </Badge>
                            {draftStatus === 'sent' ? (
                              <span className="rounded-full bg-[#E3F4EC] px-2.5 py-0.5 text-xs font-medium text-[#0B5E44] dark:bg-emerald-950/50 dark:text-emerald-300">
                                {invitedLabel || 'Đã mời phỏng vấn'}
                              </span>
                            ) : draftStatus ? (
                              <span className="rounded-full bg-[#FFF3DC] px-2.5 py-0.5 text-xs font-medium text-[#6B4200] dark:bg-amber-950/50 dark:text-amber-300">
                                Có bản nháp
                              </span>
                            ) : null}
                            {unlockedPii && (
                              <span className="font-mono text-xs text-muted-foreground">{row.maskedCode}</span>
                            )}
                            {row.isScoreOverridden && (
                              <Badge
                                variant="outline"
                                className="h-5 border-violet-200 bg-violet-50 px-1.5 text-[11px] text-violet-700 dark:border-violet-900 dark:bg-violet-950/50 dark:text-violet-300"
                              >
                                Đã sửa
                              </Badge>
                            )}
                            {row.batchContextStatus && (() => {
                              const meta = getBatchContextBadgeMeta(row.batchContextStatus, row.batchContextMode)
                              const modeText = row.batchContextMode
                                ? BATCH_CONTEXT_MODE_LABELS[row.batchContextMode]
                                : ''
                              const tip = [meta.label, modeText, row.batchContextNote].filter(Boolean).join(' · ')
                              return (
                                <Badge
                                  variant="outline"
                                  title={tip}
                                  className={cn('h-5 px-1.5 text-[11px] font-medium', meta.className)}
                                >
                                  {meta.shortLabel}
                                </Badge>
                              )
                            })()}
                          </div>

                          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[13px] text-muted-foreground">
                            {subtitleParts.length > 0 ? (
                              <span>{subtitleParts.join(' · ')}</span>
                            ) : (
                              <span className="font-mono text-xs">{shownFilename}</span>
                            )}
                          </div>

                          {matchedSkills.length > 0 && (
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="w-[78px] shrink-0 text-xs text-muted-foreground">Điểm mạnh</span>
                              {matchedSkills.slice(0, 3).map((skill) => (
                                <span
                                  key={skill}
                                  className="rounded-full bg-[#E3F4EC] px-2.5 py-0.5 text-xs font-medium text-[#0B5E44] dark:bg-emerald-950/50 dark:text-emerald-300"
                                >
                                  {skill}
                                </span>
                              ))}
                              {matchedSkills.length > 3 && (
                                <span className="text-xs text-muted-foreground">+{matchedSkills.length - 3}</span>
                              )}
                            </div>
                          )}

                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="w-[78px] shrink-0 text-xs text-muted-foreground">Cần hỏi sâu</span>
                            {missingSkills.length > 0 || warningFlags.length > 0 ? (
                              <>
                                {missingSkills.slice(0, 2).map((skill) => (
                                  <span
                                    key={skill}
                                    className="rounded-full bg-[#FDE8E8] px-2.5 py-0.5 text-xs font-medium text-[#9B1C1C] dark:bg-rose-950/50 dark:text-rose-300"
                                  >
                                    Thiếu {skill}
                                  </span>
                                ))}
                                {warningFlags.slice(0, 2).map((flagCode) => {
                                  const meta = WARNING_FLAG_META[flagCode]
                                  return (
                                    <span
                                      key={flagCode}
                                      className="rounded-full bg-[#FDE8E8] px-2.5 py-0.5 text-xs font-medium text-[#9B1C1C] dark:bg-rose-950/50 dark:text-rose-300"
                                    >
                                      {meta?.shortLabel ?? flagCode}
                                    </span>
                                  )
                                })}
                              </>
                            ) : (
                              <span className="text-xs text-emerald-700 dark:text-emerald-400">
                                Đủ kỹ năng JD · tập trung hỏi độ sâu thực chiến
                              </span>
                            )}
                          </div>
                        </div>

                        <div
                          className="grid w-full shrink-0 grid-cols-[auto_1fr_auto] items-center gap-x-2.5 gap-y-1.5 text-xs text-muted-foreground lg:w-[215px]"
                          title="Kỹ năng · Kinh nghiệm · Học vấn · Ngôn ngữ"
                        >
                          {pillars.map((p) => (
                            <div key={p.label} className="contents">
                              <span title={p.full}>{p.label}</span>
                              <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                                <div
                                  className="h-full rounded-full bg-[#0E7C5A]"
                                  style={{ width: `${Math.max(0, Math.min(100, p.val))}%` }}
                                />
                              </div>
                              <b className="tabular-nums text-foreground">{p.val.toFixed(0)}</b>
                            </div>
                          ))}
                        </div>

                        <div
                          className="flex shrink-0 flex-row flex-wrap gap-2 lg:w-[176px] lg:flex-col"
                          onClick={(e) => e.stopPropagation()}
                        >
                          {canCheck && (
                            <Button
                              type="button"
                              variant={draftStatus ? 'outline' : 'default'}
                              className={cn(
                                'h-10 rounded-[10px] px-4 text-sm font-semibold',
                                !draftStatus && 'bg-[#0E7C5A] text-white hover:bg-[#0B5E44]',
                              )}
                              onMouseEnter={() => { void import('@/features/interviews/email-draft-modal') }}
                              onClick={() => setEmailDraftRow(row)}
                            >
                              <Mail className="mr-1.5 size-4" />
                              {draftStatus === 'sent'
                                ? 'Đã mời (xem lịch)'
                                : draftStatus
                                  ? 'Xem bản nháp'
                                  : 'Soạn email mời'}
                            </Button>
                          )}
                          <Button
                            variant="outline"
                            className="h-10 rounded-[10px] px-4 text-sm font-semibold"
                            asChild
                          >
                            <Link to={ROUTES.interviewForScreening(campaign.id, row.id)}>Chuẩn bị phỏng vấn</Link>
                          </Button>
                        </div>
                      </div>

                      <div
                        className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5 text-xs text-muted-foreground"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <span className="truncate" title={row.finalReason ?? undefined}>
                          {row.finalDecidedByName ? `Chốt bởi ${row.finalDecidedByName}` : 'Đã chốt Pass CV'}
                          {(row.evidenceQuoteCount ?? 0) > 0 ? ` · ${row.evidenceQuoteCount} dẫn chứng` : ''}
                        </span>
                        <div className="flex items-center gap-1">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            className="h-7 px-2 text-xs"
                            onClick={() => openViewer(row.id, 'xai')}
                          >
                            <Eye className="mr-1 size-3.5" /> Xem CV & XAI
                          </Button>
                          <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                className="size-7"
                                aria-label={`Thêm thao tác cho ${row.maskedCode}`}
                              >
                                <MoreHorizontal className="size-4" />
                              </Button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className="w-52">
                              <DropdownMenuLabel className="font-mono text-xs">{row.maskedCode}</DropdownMenuLabel>
                              <DropdownMenuSeparator />
                              <DropdownMenuItem onClick={() => openViewer(row.id, 'xai')}>
                                <Eye className="size-4" /> Đối chiếu CV & XAI
                              </DropdownMenuItem>
                              {canCheck && !archived && (
                                <>
                                  <DropdownMenuSeparator />
                                  <DropdownMenuItem onClick={() => openViewer(row.id, 'hitl')}>
                                    <ShieldCheck className="size-4 text-emerald-600" /> Trả lại / Đổi quyết định
                                  </DropdownMenuItem>
                                </>
                              )}
                              <DropdownMenuSeparator />
                              <DropdownMenuItem onClick={() => openViewer(row.id, 'history')}>
                                Xem lịch sử duyệt
                              </DropdownMenuItem>
                            </DropdownMenuContent>
                          </DropdownMenu>
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          ) : (
            <div className="overflow-x-auto rounded-lg border bg-card">
              <Table>
                <TableHeader>
                  <TableRow className="bg-muted/30 hover:bg-muted/30">
                    {showSelection && (
                      <TableHead className="w-10 text-center">
                        <Checkbox
                          checked={allPageSelected}
                          onCheckedChange={toggleSelectAllPage}
                          aria-label="Chọn tất cả hồ sơ trang này"
                        />
                      </TableHead>
                    )}
                    <TableHead className="w-12 text-center">#</TableHead>
                    <TableHead className="min-w-[230px]">Ứng viên (Ẩn danh)</TableHead>
                    <TableHead className="min-w-[175px]">Điểm & 3 trụ cột</TableHead>
                    <TableHead className="min-w-[260px]">
                      {stage === 'review'
                        ? 'Kết luận AI & Cờ cảnh báo'
                        : stage === 'approval'
                          ? 'Đề xuất sơ duyệt'
                          : 'Lý do loại'}
                    </TableHead>
                    <TableHead className="w-[215px] text-right">Thao tác</TableHead>
                  </TableRow>
                </TableHeader>

                <TableBody>
                  {items.map((row) => {
                    const isChecked = selectedIds.includes(row.id)
                    const shownFilename = effectiveBlind
                      ? maskFilenameForBlindMode(row.maskedCode, row.originalFilename)
                      : row.originalFilename
                    const warningFlags = row.warningFlags ?? []
                    const knockoutReasons = row.knockoutReasons ?? []

                    return (
                      <TableRow
                        key={row.id}
                        className={cn('cursor-pointer hover:bg-muted/40', isChecked && 'bg-primary/5')}
                        onMouseEnter={() => prefetchCandidateViewer(row.id)}
                        onClick={() => openViewer(row.id, stage === 'approval' && canCheck ? 'hitl' : 'xai')}
                      >
                        {showSelection && (
                          <TableCell className="text-center" onClick={(e) => e.stopPropagation()}>
                            <Checkbox
                              checked={isChecked}
                              onCheckedChange={(checked) => toggleRowSelection(row.id, checked)}
                              aria-label={`Chọn ${row.maskedCode}`}
                            />
                          </TableCell>
                        )}

                        <TableCell className="text-center font-mono text-xs font-semibold text-muted-foreground">
                          {row.rankPosition ?? '—'}
                        </TableCell>

                        {/* Cột Ứng viên ẩn danh cho các tab Review / Approval / Rejected */}
                        <TableCell>
                          <div className="space-y-0.5">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="font-mono text-sm font-semibold">{row.maskedCode}</span>
                              {row.attachmentCount > 0 && (
                                <Badge variant="secondary" className="h-4 px-1.5 text-[10px]">
                                  +{row.attachmentCount} tệp
                                </Badge>
                              )}
                            </div>
                            <div className="max-w-[220px] truncate font-mono text-[11px] text-muted-foreground">
                              {shownFilename}
                            </div>
                          </div>
                        </TableCell>

                        {/* Cột Điểm gọn: Điểm tổng đậm + 1 dòng 3 trụ cột nhẹ nhàng */}
                        <TableCell>
                          <div className="space-y-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span
                                className={cn('text-base font-bold tabular-nums', formatScoreColor(row.overallScore))}
                              >
                                {row.overallScore.toFixed(1)}
                              </span>
                              {row.isScoreOverridden && (
                                <Badge
                                  variant="outline"
                                  className="h-4 border-violet-200 bg-violet-50 px-1 text-[10px] text-violet-700 dark:border-violet-900 dark:bg-violet-950/50 dark:text-violet-300"
                                >
                                  Đã sửa
                                </Badge>
                              )}
                              {row.hasPendingOverride && row.proposedScore != null && (
                                <Badge
                                  variant="outline"
                                  className="h-4 border-violet-300 bg-violet-50 px-1.5 font-mono text-[10px] text-violet-700 dark:border-violet-800 dark:bg-violet-950/50 dark:text-violet-300"
                                >
                                  → {row.proposedScore.toFixed(1)}
                                </Badge>
                              )}
                            </div>
                            <div
                              className="font-mono text-[11px] text-muted-foreground tabular-nums"
                              title="Kỹ năng · Kinh nghiệm · Học vấn · Lĩnh vực"
                            >
                              KNg {row.skillScore.toFixed(0)} · KNh {row.experienceScore.toFixed(0)} · HV{' '}
                              {row.educationScore.toFixed(0)} · LV {row.domainScore.toFixed(0)}
                            </div>
                          </div>
                        </TableCell>

                        {/* Cột Ngữ cảnh thích ứng theo từng Tab */}
                        <TableCell>
                          {stage === 'review' && (
                            <div className="space-y-1.5">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <VerdictBadge verdict={row.verdict} compact />
                                {row.batchContextStatus && (() => {
                                  const meta = getBatchContextBadgeMeta(row.batchContextStatus, row.batchContextMode)
                                  const modeText = row.batchContextMode
                                    ? BATCH_CONTEXT_MODE_LABELS[row.batchContextMode]
                                    : ''
                                  const tip = [meta.label, modeText, row.batchContextNote].filter(Boolean).join(' · ')
                                  return (
                                    <Badge
                                      variant="outline"
                                      title={tip}
                                      className={cn('px-1.5 py-0 text-[10px] font-medium', meta.className)}
                                    >
                                      {meta.shortLabel}
                                    </Badge>
                                  )
                                })()}
                                {warningFlags.map((flagCode) => {
                                  const meta = WARNING_FLAG_META[flagCode]
                                  return (
                                    <Badge
                                      key={flagCode}
                                      variant="outline"
                                      title={meta?.label ?? flagCode}
                                      className={cn('px-1.5 py-0 text-[10px]', meta?.className)}
                                    >
                                      {flagCode === 'knockout_failed' ? (
                                        <ShieldAlert className="mr-1 size-2.5" />
                                      ) : (
                                        <AlertTriangle className="mr-1 size-2.5" />
                                      )}
                                      {meta?.shortLabel ?? flagCode}
                                    </Badge>
                                  )
                                })}
                              </div>
                              {row.hitlStatus === 'returned_to_pending' && (
                                <div
                                  className="max-w-[260px] truncate text-[11px] font-medium text-amber-700 dark:text-amber-400"
                                  title={row.returnedFeedback ?? 'HR Manager yêu cầu xem lại'}
                                >
                                  ↩ Trả lại: {row.returnedFeedback || 'Cần kiểm chứng lại'}
                                </div>
                              )}
                            </div>
                          )}

                          {stage === 'approval' && (
                            <div className="space-y-1">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <HitlStatusBadge status={row.hitlStatus} compact />
                                {row.batchContextStatus && (() => {
                                  const meta = getBatchContextBadgeMeta(row.batchContextStatus, row.batchContextMode)
                                  const modeText = row.batchContextMode
                                    ? BATCH_CONTEXT_MODE_LABELS[row.batchContextMode]
                                    : ''
                                  const tip = [meta.label, modeText, row.batchContextNote].filter(Boolean).join(' · ')
                                  return (
                                    <Badge
                                      variant="outline"
                                      title={tip}
                                      className={cn('px-1.5 py-0 text-[10px] font-medium', meta.className)}
                                    >
                                      {meta.shortLabel}
                                    </Badge>
                                  )
                                })()}
                                {row.hasPendingOverride && (
                                  <Badge
                                    variant="outline"
                                    className="border-violet-200 bg-violet-50 text-[10px] text-violet-700 dark:border-violet-900 dark:bg-violet-950/50 dark:text-violet-300"
                                  >
                                    Chờ duyệt sửa điểm
                                  </Badge>
                                )}
                              </div>
                              {(row.proposedByName || row.proposalReason) && (
                                <p
                                  className="max-w-[280px] truncate text-xs text-muted-foreground"
                                  title={row.proposalReason ?? undefined}
                                >
                                  {row.proposedByName ? `${row.proposedByName}: ` : ''}
                                  {row.proposalReason || 'Không có ghi chú thêm'}
                                </p>
                              )}
                            </div>
                          )}

                          {stage === 'rejected' && (
                            <div className="space-y-1">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <VerdictBadge verdict={row.verdict} compact />
                                {row.batchContextStatus && (() => {
                                  const meta = getBatchContextBadgeMeta(row.batchContextStatus, row.batchContextMode)
                                  const modeText = row.batchContextMode
                                    ? BATCH_CONTEXT_MODE_LABELS[row.batchContextMode]
                                    : ''
                                  const tip = [meta.label, modeText, row.batchContextNote].filter(Boolean).join(' · ')
                                  return (
                                    <Badge
                                      variant="outline"
                                      title={tip}
                                      className={cn('px-1.5 py-0 text-[10px] font-medium', meta.className)}
                                    >
                                      {meta.shortLabel}
                                    </Badge>
                                  )
                                })()}
                                {!row.knockoutPassed && (
                                  <Badge variant="destructive" className="h-5 px-1.5 text-[10px]">
                                    Loại Vòng 1
                                  </Badge>
                                )}
                              </div>
                              <p
                                className="max-w-[260px] truncate text-xs text-muted-foreground"
                                title={row.finalReason ?? knockoutReasons[0] ?? undefined}
                              >
                                {row.finalReason || knockoutReasons[0] || 'Đã chốt loại hồ sơ'}
                              </p>
                            </div>
                          )}
                        </TableCell>

                        {/* Cột Thao tác trực diện theo vai trò & bước hiện tại */}
                        <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                          <div className="inline-flex items-center justify-end gap-1.5">
                            {stage === 'review' && (
                              <>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  className="h-8 px-2 text-xs"
                                  onClick={() => openViewer(row.id, 'xai')}
                                >
                                  <Eye className="mr-1 size-3.5" /> XAI
                                </Button>
                                {!archived && (
                                  canCheck ? (
                                    row.hasPendingOverride ? (
                                      <Button
                                        type="button"
                                        size="sm"
                                        variant="outline"
                                        className="h-8 border-violet-300 px-2.5 text-xs text-violet-700 hover:bg-violet-50 dark:border-violet-800 dark:text-violet-300"
                                        onClick={() => openViewer(row.id, 'hitl')}
                                      >
                                        <SlidersHorizontal className="mr-1 size-3.5" /> Duyệt điểm
                                      </Button>
                                    ) : (
                                      <Button
                                        type="button"
                                        size="sm"
                                        className="h-8 bg-emerald-600 px-2.5 text-xs text-primary-foreground hover:bg-emerald-700"
                                        onClick={() => setQuickApproveRow(row)}
                                      >
                                        <CheckCircle2 className="mr-1 size-3.5" /> Chốt SL
                                      </Button>
                                    )
                                  ) : (
                                    <Button
                                      type="button"
                                      variant="outline"
                                      size="sm"
                                      className="h-8 border-sky-200 px-2.5 text-xs text-sky-700 hover:bg-sky-50 dark:border-sky-900 dark:text-sky-300 dark:hover:bg-sky-950/40"
                                      onClick={() => setProposeModal({ action: 'PROPOSE_SHORTLIST', singleRow: row })}
                                    >
                                      <Send className="mr-1 size-3" /> Đề xuất SL
                                    </Button>
                                  )
                                )}
                              </>
                            )}

                            {stage === 'approval' && (
                              <>
                                {canCheck && !archived ? (
                                  row.hasPendingOverride ? (
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="outline"
                                      className="h-8 border-violet-300 px-2.5 text-xs text-violet-700 hover:bg-violet-50 dark:border-violet-800 dark:text-violet-300"
                                      onClick={() => openViewer(row.id, 'hitl')}
                                    >
                                      <SlidersHorizontal className="mr-1 size-3.5" /> Duyệt điểm
                                    </Button>
                                  ) : (
                                    <Button
                                      type="button"
                                      size="sm"
                                      className="h-8 bg-emerald-600 px-2.5 text-xs text-primary-foreground hover:bg-emerald-700"
                                      onClick={() => setQuickApproveRow(row)}
                                    >
                                      <CheckCircle2 className="mr-1 size-3.5" /> Chốt SL
                                    </Button>
                                  )
                                ) : (
                                  <Button
                                    type="button"
                                    variant="ghost"
                                    size="sm"
                                    className="h-8 px-2 text-xs"
                                    onClick={() => openViewer(row.id, 'xai')}
                                  >
                                    <Eye className="mr-1 size-3.5" /> Xem XAI
                                  </Button>
                                )}
                              </>
                            )}

                            {stage === 'rejected' && (
                              <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                className="h-8 px-2.5 text-xs"
                                onClick={() => openViewer(row.id, 'xai')}
                              >
                                <Eye className="mr-1 size-3.5" /> Xem CV & XAI
                              </Button>
                            )}

                            {/* Menu phụ gọn cho các thao tác ít dùng hơn */}
                            <DropdownMenu>
                              <DropdownMenuTrigger asChild>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  className="size-8"
                                  aria-label={`Thêm thao tác cho ${row.maskedCode}`}
                                >
                                  <MoreHorizontal className="size-4" />
                                </Button>
                              </DropdownMenuTrigger>
                              <DropdownMenuContent align="end" className="w-52">
                                <DropdownMenuLabel className="font-mono text-xs">{row.maskedCode}</DropdownMenuLabel>
                                <DropdownMenuSeparator />
                                <DropdownMenuItem onClick={() => openViewer(row.id, 'xai')}>
                                  <Eye className="size-4" /> Đối chiếu CV & XAI
                                </DropdownMenuItem>

                                {!canCheck && !archived && (stage === 'review' || stage === 'approval') && (
                                  <>
                                    {stage === 'approval' && (
                                      <DropdownMenuItem
                                        onClick={() => setProposeModal({ action: 'PROPOSE_SHORTLIST', singleRow: row })}
                                      >
                                        <Send className="size-4 text-sky-600" /> Đề xuất Shortlist
                                      </DropdownMenuItem>
                                    )}
                                    <DropdownMenuItem
                                      onClick={() => setProposeModal({ action: 'PROPOSE_REJECT', singleRow: row })}
                                    >
                                      <ThumbsDown className="size-4 text-orange-600" /> Đề xuất Loại
                                    </DropdownMenuItem>
                                    <DropdownMenuItem onClick={() => openViewer(row.id, 'hitl')}>
                                      <SlidersHorizontal className="size-4 text-violet-600" /> Đề xuất sửa điểm
                                    </DropdownMenuItem>
                                  </>
                                )}

                                {canCheck && !archived && (
                                  <>
                                    <DropdownMenuSeparator />
                                    {(stage === 'review' || stage === 'approval') && (
                                      <>
                                        {!row.hasPendingOverride && (
                                          <DropdownMenuItem onClick={() => setQuickApproveRow(row)}>
                                            <CheckCircle2 className="size-4 text-emerald-600" /> Chốt Shortlist
                                          </DropdownMenuItem>
                                        )}
                                        <DropdownMenuItem
                                          onClick={() => setFinalModal({ decision: 'FINAL_REJECTED', singleRow: row })}
                                        >
                                          <XCircle className="size-4 text-destructive" /> Chốt Loại (Reject)
                                        </DropdownMenuItem>
                                      </>
                                    )}
                                    <DropdownMenuItem onClick={() => openViewer(row.id, 'hitl')}>
                                      <ShieldCheck className="size-4 text-emerald-600" />
                                      {stage === 'rejected'
                                        ? 'Trả lại / Đổi quyết định'
                                        : 'Mở Cổng Phê duyệt (Final Gate)'}
                                    </DropdownMenuItem>
                                  </>
                                )}

                                <DropdownMenuSeparator />
                                <DropdownMenuItem onClick={() => openViewer(row.id, 'history')}>
                                  Xem lịch sử duyệt
                                </DropdownMenuItem>
                              </DropdownMenuContent>
                            </DropdownMenu>
                          </div>
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </div>
          )}

          <DataPagination
            page={page - 1}
            totalPages={totalPages}
            totalElements={data.total}
            pageSize={PAGE_SIZE}
            onPageChange={(zeroBased) => setPage(zeroBased + 1)}
            itemName="ứng viên"
          />
        </div>
      )}

      {/* Side-by-Side XAI Viewer & HITL Modal */}
      {viewerScreeningId && (
        <Suspense fallback={null}>
          <ShortlistDetailDialog
            key={`${viewerScreeningId}-${viewerInitialTab}`}
            campaignId={campaign.id}
            screeningId={viewerScreeningId}
            candidateIds={pageIds}
            onNavigate={(nextId) => setViewerScreeningId(nextId)}
            open
            onOpenChange={(isOpen) => {
              if (!isOpen) setViewerScreeningId(null)
            }}
            blindMode={effectiveBlind}
            initialRightTab={viewerInitialTab}
            disabled={archived}
            onGoToStage={switchStage}
          />
        </Suspense>
      )}

      {/* Single / Bulk Propose Dialog (Maker) */}
      {proposeModal !== null && (
        <Suspense fallback={null}>
          <ProposeReviewDialog
            open
            onOpenChange={(isOpen) => {
              if (!isOpen) setProposeModal(null)
            }}
            action={proposeModal.action}
            targetLabel={
              proposeModal.singleRow ? proposeModal.singleRow.maskedCode : `${selectedIds.length} hồ sơ đã chọn`
            }
            isPending={singleProposeMutation.isPending || bulkProposeMutation.isPending}
            onSubmitAction={handleSubmitPropose}
          />
        </Suspense>
      )}

      {/* Quick 1-click Confirm Final Shortlist (HR Manager) */}
      <AlertDialog open={quickApproveRow !== null} onOpenChange={(isOpen) => !isOpen && setQuickApproveRow(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Chốt Shortlist cho {quickApproveRow?.maskedCode}?</AlertDialogTitle>
            <AlertDialogDescription asChild>
              <div className="space-y-1.5 text-xs text-muted-foreground">
                <p>
                  Ứng viên đạt <strong>{quickApproveRow?.overallScore.toFixed(1)} / 100</strong> điểm sẽ được chuyển sang{' '}
                  <strong>Shortlist đã chốt</strong> và mở khoá thông tin liên hệ (Họ tên, Email, SĐT) cùng bản gốc PDF để
                  chuẩn bị phỏng vấn.
                </p>
                {(quickApproveRow?.warningFlags.length ?? 0) > 0 && (
                  <p className="font-medium text-amber-700 dark:text-amber-400">
                    Lưu ý: Hồ sơ này có {quickApproveRow?.warningFlags.length} cờ cảnh báo. Hãy chắc chắn bạn đã kiểm
                    chứng kỹ dẫn chứng trên văn bản ẩn danh.
                  </p>
                )}
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={singleFinalMutation.isPending}>Huỷ</AlertDialogCancel>
            <AlertDialogAction
              disabled={singleFinalMutation.isPending}
              onClick={(e) => {
                e.preventDefault()
                handleConfirmQuickApprove()
              }}
            >
              {singleFinalMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
              Chốt Shortlist & Mở PII
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* Single / Bulk Final HITL Decision Dialog (HR Manager / Admin) */}
      {finalModal !== null && (
        <Suspense fallback={null}>
          <BulkFinalDecisionDialog
            open
            onOpenChange={(isOpen) => {
              if (!isOpen) setFinalModal(null)
            }}
            decision={finalModal.decision}
            count={finalModal.singleRow ? 1 : selectedIds.length}
            isPending={singleFinalMutation.isPending || bulkFinalMutation.isPending}
            onSubmitDecision={handleSubmitBulkFinal}
          />
        </Suspense>
      )}

      {emailDraftRow && (
        <Suspense fallback={null}>
          <EmailDraftModal
            open={Boolean(emailDraftRow)}
            onOpenChange={(isOpen) => {
              if (!isOpen) setEmailDraftRow(null)
            }}
            screeningId={emailDraftRow.id}
            maskedCode={emailDraftRow.maskedCode}
            candidateName={!effectiveBlind ? emailDraftRow.candidatePii?.fullName : undefined}
            candidateEmail={!effectiveBlind ? emailDraftRow.candidatePii?.email : undefined}
            positionTitle={campaign.name}
            onSent={() => void screeningsQuery.refetch()}
          />
        </Suspense>
      )}
    </div>
  )
}
