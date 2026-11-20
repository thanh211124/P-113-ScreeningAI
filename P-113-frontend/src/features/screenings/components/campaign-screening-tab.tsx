import { useState } from 'react'
import {
  AlertTriangle,
  ArrowUpDown,
  CheckCircle2,
  Download,
  Eye,
  EyeOff,
  FileSpreadsheet,
  FilterX,
  MoreHorizontal,
  RotateCcw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  ThumbsDown,
  Users,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import DataPagination from '@/components/data-pagination'
import EmptyState from '@/components/empty-state'
import ErrorState from '@/components/error-state'
import BatchResumeUploadDialog from '@/features/screenings/components/batch-resume-upload-dialog'
import BulkFinalDecisionDialog from '@/features/screenings/components/bulk-final-decision-dialog'
import HitlStatusBadge from '@/features/screenings/components/hitl-status-badge'
import ProposeReviewDialog from '@/features/screenings/components/propose-review-dialog'
import ScreeningDetailDialog from '@/features/screenings/components/screening-detail-dialog'
import VerdictBadge from '@/features/screenings/components/verdict-badge'
import {
  WARNING_FLAG_META,
  formatBarColor,
  formatScoreColor,
  maskFilenameForBlindMode,
} from '@/features/screenings/screening-labels'
import { getErrorMessage } from '@/api/api-error'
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
} from '@/hooks/use-screenings'
import { cn } from '@/lib/utils'
import type { FinalDecisionFormInput, ProposeReviewFormInput } from '@/lib/validation'
import type {
  AIVerdict,
  CampaignDetail,
  FinalGateDecision,
  HITLQueueFilter,
  HITLStatus,
  ProposeAction,
  ScreeningFlagFilter,
  ScreeningSortBy,
  ScreeningSummary,
} from '@/types/api'

const PAGE_SIZE = 15

interface CampaignScreeningTabProps {
  campaign: CampaignDetail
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

export default function CampaignScreeningTab({ campaign }: CampaignScreeningTabProps) {
  const { user } = useAuth()
  const canCheck = isHRManager(user?.role) || isAdmin(user?.role)

  // Blind Mode mặc định BẬT để chống thiên kiến theo UC-04 (đồng bộ cả tầng API)
  const [blindMode, setBlindMode] = useState(true)

  // Bộ lọc (US-15)
  const [search, setSearch] = useState('')
  const [verdictFilter, setVerdictFilter] = useState<string>('all')
  const [hitlStatusFilter, setHitlStatusFilter] = useState<string>('all')
  const [hitlQueueFilter, setHitlQueueFilter] = useState<HITLQueueFilter | undefined>(undefined)
  const [flagFilter, setFlagFilter] = useState<string>('all')
  const [minScoreInput, setMinScoreInput] = useState<string>('')
  const [maxScoreInput, setMaxScoreInput] = useState<string>('')
  const [sortBy, setSortBy] = useState<ScreeningSortBy>('rank')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('asc')
  const [page, setPage] = useState(1)

  // Chọn nhiều dòng (US-17 & US-18)
  const [selectedIds, setSelectedIds] = useState<string[]>([])

  // Dialog states
  const [viewerScreeningId, setViewerScreeningId] = useState<string | null>(null)
  const [viewerInitialTab, setViewerInitialTab] = useState<'xai' | 'hitl' | 'history'>('xai')
  const [proposeModal, setProposeModal] = useState<{
    action: ProposeAction
    singleRow?: ScreeningSummary
  } | null>(null)
  const [bulkFinalDecision, setBulkFinalDecision] = useState<FinalGateDecision | null>(null)

  const debouncedSearch = useDebounce(search, 300)
  const archived = campaign.status === 'archived'
  const effectiveBlind = canCheck ? blindMode : true

  const parsedMin = minScoreInput.trim() === '' ? undefined : Number(minScoreInput)
  const parsedMax = maxScoreInput.trim() === '' ? undefined : Number(maxScoreInput)
  const validMin =
    parsedMin !== undefined && Number.isFinite(parsedMin) ? Math.max(0, Math.min(100, parsedMin)) : undefined
  const validMax =
    parsedMax !== undefined && Number.isFinite(parsedMax) ? Math.max(0, Math.min(100, parsedMax)) : undefined

  const filterParams = {
    q: debouncedSearch.trim() || undefined,
    verdict: verdictFilter === 'all' ? undefined : (verdictFilter as AIVerdict),
    hitlStatus: hitlStatusFilter === 'all' ? undefined : (hitlStatusFilter as HITLStatus),
    hitlQueue: hitlQueueFilter,
    flagType: flagFilter === 'all' ? undefined : (flagFilter as ScreeningFlagFilter),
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
  const bulkFinalMutation = useBulkFinalDecisionScreenings(campaign.id)

  const data = screeningsQuery.data
  const items = data?.items ?? []
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1
  const totalUnfiltered = data?.totalCount ?? campaign.screeningCount

  const hasActiveFilters = Boolean(
    debouncedSearch.trim() ||
      verdictFilter !== 'all' ||
      hitlStatusFilter !== 'all' ||
      hitlQueueFilter !== undefined ||
      flagFilter !== 'all' ||
      validMin !== undefined ||
      validMax !== undefined,
  )

  const pageIds = items.map((r) => r.id)
  const allPageSelected = pageIds.length > 0 && pageIds.every((id) => selectedIds.includes(id))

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

  function resetAllFilters() {
    setSearch('')
    setVerdictFilter('all')
    setHitlStatusFilter('all')
    setHitlQueueFilter(undefined)
    setFlagFilter('all')
    setMinScoreInput('')
    setMaxScoreInput('')
    setSortBy('rank')
    setSortOrder('asc')
    setPage(1)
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
          toast.success(`Đã xuất bảng xếp hạng (${format.toUpperCase()})`)
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể xuất file bảng xếp hạng.')),
      },
    )
  }

  function handleRunAutoShortlist() {
    autoShortlistMutation.mutate(
      { minScore: 80 },
      {
        onSuccess: (res) => {
          toast.success(`Đã xếp hạng & lọc tự động ${res.shortlistedCount} ứng viên (điểm ≥ ${res.minScore})`)
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể chạy lọc tự động.')),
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
                ? `Đã đề xuất Shortlist cho ${target.maskedCode}.`
                : `Đã đề xuất Loại cho ${target.maskedCode}.`,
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
            `Sơ duyệt hàng loạt: ${res.processedCount} thành công${
              res.failedCount > 0 ? `, ${res.failedCount} bỏ qua (${failedDetails || 'đã chốt cuối'})` : ''
            }.`,
          )
          setSelectedIds([])
          setProposeModal(null)
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể sơ duyệt hàng loạt.')),
      },
    )
  }

  function handleSubmitBulkFinal(values: FinalDecisionFormInput) {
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
            `Final HITL Gate: ${res.processedCount} hồ sơ cập nhật${
              res.failedCount > 0 ? `, ${res.failedCount} bỏ qua (${failedDetails || 'cần duyệt sửa điểm trước'})` : ''
            }.`,
          )
          setSelectedIds([])
          setBulkFinalDecision(null)
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể chốt phê duyệt hàng loạt.')),
      },
    )
  }

  function openViewer(id: string, tab: 'xai' | 'hitl' | 'history' = 'xai') {
    setViewerInitialTab(tab)
    setViewerScreeningId(id)
  }

  const proposedTotal = (data?.proposedShortlistCount ?? 0) + (data?.proposedRejectCount ?? 0)
  const pendingOverrides = data?.pendingOverrideCount ?? 0

  return (
    <div className="space-y-5">
      {/* HR Manager Checker Queue Callout (UC-12 & UC-13) */}
      {canCheck && (proposedTotal > 0 || pendingOverrides > 0) && (
        <Alert className="border-sky-200 bg-sky-50/70 dark:border-sky-900 dark:bg-sky-950/30">
          <ShieldCheck className="size-4 text-sky-700 dark:text-sky-400" />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <AlertTitle className="text-sm text-sky-900 dark:text-sky-300">
                Hàng đợi HR Manager cần xử lý
              </AlertTitle>
              <AlertDescription className="text-xs text-sky-800 dark:text-sky-300">
                Hiện có <strong>{proposedTotal} hồ sơ đã sơ duyệt</strong> chờ chốt Final Gate và{' '}
                <strong>{pendingOverrides} đề xuất sửa điểm</strong> chờ thẩm định.
              </AlertDescription>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant={hitlQueueFilter === 'awaiting_checker' ? 'default' : 'outline'}
                className="h-8 text-xs"
                onClick={() => {
                  setHitlStatusFilter('all')
                  setFlagFilter('all')
                  setHitlQueueFilter((prev) => (prev === 'awaiting_checker' ? undefined : 'awaiting_checker'))
                  setPage(1)
                }}
              >
                Lọc hàng đợi chờ duyệt
              </Button>
              {pendingOverrides > 0 && (
                <Button
                  type="button"
                  size="sm"
                  variant={flagFilter === 'pending_override' ? 'default' : 'outline'}
                  className="h-8 text-xs"
                  onClick={() => {
                    setHitlQueueFilter(undefined)
                    setFlagFilter((prev) => (prev === 'pending_override' ? 'all' : 'pending_override'))
                    setPage(1)
                  }}
                >
                  Xem đề xuất sửa điểm ({pendingOverrides})
                </Button>
              )}
            </div>
          </div>
        </Alert>
      )}

      {/* KPI & HITL Queue Strip (bấm để lọc nhanh) */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
        <Card
          className={cn(
            'cursor-pointer transition-colors hover:border-primary/50',
            !hasActiveFilters && 'border-primary/40',
          )}
          onClick={resetAllFilters}
        >
          <CardContent className="p-3.5">
            <div className="text-xs text-muted-foreground">Tổng hồ sơ</div>
            <div className="mt-1 text-2xl font-bold tabular-nums">{totalUnfiltered}</div>
          </CardContent>
        </Card>

        <Card
          className={cn(
            'cursor-pointer transition-colors hover:border-primary/50',
            hitlQueueFilter === 'awaiting_maker' && 'border-primary ring-1 ring-primary/30',
          )}
          onClick={() => {
            setHitlStatusFilter('all')
            setHitlQueueFilter((prev) => (prev === 'awaiting_maker' ? undefined : 'awaiting_maker'))
            setPage(1)
          }}
        >
          <CardContent className="p-3.5">
            <div className="text-xs text-muted-foreground">Chờ Recruiter sơ duyệt</div>
            <div className="mt-1 flex items-baseline gap-1.5">
              <span className="text-2xl font-bold tabular-nums">
                {(data?.pendingReviewCount ?? 0) + (data?.returnedCount ?? 0)}
              </span>
              {(data?.returnedCount ?? 0) > 0 && (
                <span className="text-[11px] font-medium text-amber-600 dark:text-amber-400">
                  ({data?.returnedCount} trả lại)
                </span>
              )}
            </div>
          </CardContent>
        </Card>

        <Card
          className={cn(
            'cursor-pointer transition-colors hover:border-sky-400',
            hitlQueueFilter === 'awaiting_checker' && 'border-sky-500 ring-1 ring-sky-400/40',
          )}
          onClick={() => {
            setHitlStatusFilter('all')
            setHitlQueueFilter((prev) => (prev === 'awaiting_checker' ? undefined : 'awaiting_checker'))
            setPage(1)
          }}
        >
          <CardContent className="p-3.5">
            <div className="text-xs text-sky-700 dark:text-sky-400">Chờ HR chốt (Đề xuất)</div>
            <div className="mt-1 flex items-baseline gap-1.5">
              <span className="text-2xl font-bold tabular-nums text-sky-700 dark:text-sky-400">{proposedTotal}</span>
              <span className="text-[11px] text-muted-foreground">
                ({data?.proposedShortlistCount ?? 0} SL · {data?.proposedRejectCount ?? 0} Loại)
              </span>
            </div>
          </CardContent>
        </Card>

        <Card
          className={cn(
            'cursor-pointer transition-colors hover:border-violet-400',
            flagFilter === 'pending_override' && 'border-violet-500 ring-1 ring-violet-400/40',
          )}
          onClick={() => {
            setHitlQueueFilter(undefined)
            setFlagFilter((prev) => (prev === 'pending_override' ? 'all' : 'pending_override'))
            setPage(1)
          }}
        >
          <CardContent className="p-3.5">
            <div className="flex items-center gap-1 text-xs text-violet-700 dark:text-violet-400">
              <SlidersHorizontal className="size-3" /> Chờ duyệt sửa điểm
            </div>
            <div className="mt-1 text-2xl font-bold tabular-nums text-violet-700 dark:text-violet-400">
              {pendingOverrides}
            </div>
          </CardContent>
        </Card>

        <Card
          className={cn(
            'cursor-pointer transition-colors hover:border-emerald-400',
            hitlStatusFilter === 'final_shortlisted' && 'border-emerald-500 ring-1 ring-emerald-400/40',
          )}
          onClick={() => {
            setHitlQueueFilter(undefined)
            setHitlStatusFilter((prev) => (prev === 'final_shortlisted' ? 'all' : 'final_shortlisted'))
            setPage(1)
          }}
        >
          <CardContent className="p-3.5">
            <div className="flex items-center gap-1 text-xs text-emerald-700 dark:text-emerald-400">
              <CheckCircle2 className="size-3" /> Chốt Shortlist (Final)
            </div>
            <div className="mt-1 text-2xl font-bold tabular-nums text-emerald-600 dark:text-emerald-400">
              {data?.finalShortlistedCount ?? data?.shortlistedCount ?? 0}
            </div>
          </CardContent>
        </Card>

        <Card
          className={cn(
            'cursor-pointer transition-colors hover:border-amber-400',
            flagFilter === 'any' && 'border-amber-500 ring-1 ring-amber-400/40',
          )}
          onClick={() => {
            setHitlQueueFilter(undefined)
            setFlagFilter((prev) => (prev === 'any' ? 'all' : 'any'))
            setPage(1)
          }}
        >
          <CardContent className="p-3.5">
            <div className="flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400">
              <AlertTriangle className="size-3" /> Có cờ cảnh báo
            </div>
            <div className="mt-1 text-2xl font-bold tabular-nums text-amber-600 dark:text-amber-400">
              {data?.anomalyCount ?? 0}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Main Blind Shortlist Leaderboard Card */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle className="text-base">Bảng xếp hạng Shortlist ẩn danh (Blind Mode)</CardTitle>
              <Badge
                variant="outline"
                className={cn(
                  'gap-1 text-[11px]',
                  effectiveBlind
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300'
                    : 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
                )}
              >
                {effectiveBlind ? <EyeOff className="size-3" /> : <Eye className="size-3" />}
                {effectiveBlind ? 'Blind Mode: BẬT' : 'Chế độ mở (HR Manager)'}
              </Badge>
              {hasActiveFilters && data && (
                <Badge variant="secondary" className="text-[11px]">
                  Đang lọc: {data.total} / {totalUnfiltered} hồ sơ
                </Badge>
              )}
            </div>
            <CardDescription className="text-xs">
              Ẩn danh hoàn toàn danh tính và tên file gốc ở cả API lẫn giao diện; thông tin PII chỉ mở khoá sau khi HR
              Manager chốt <code className="font-mono">FINAL_SHORTLISTED</code>.
            </CardDescription>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {canCheck && (
              <label className="flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-xs">
                <span className="text-muted-foreground">Blind Mode</span>
                <Switch checked={blindMode} onCheckedChange={setBlindMode} aria-label="Bật/tắt Blind Mode" />
              </label>
            )}

            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={exportMutation.isPending || (data?.total ?? 0) === 0}
                >
                  {exportMutation.isPending ? (
                    <Spinner className="mr-1.5 size-3.5" />
                  ) : (
                    <Download className="mr-1.5 size-4" />
                  )}
                  Xuất Excel / CSV
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-60">
                <DropdownMenuLabel>Xuất danh sách ({data?.total ?? 0} hồ sơ)</DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={() => handleExport('xlsx')}>
                  <FileSpreadsheet className="size-4 text-emerald-600" /> Xuất Excel (.xlsx)
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => handleExport('csv')}>
                  <Download className="size-4 text-sky-600" /> Xuất CSV (.csv · UTF-8)
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            <Button
              variant="outline"
              size="sm"
              disabled={archived || autoShortlistMutation.isPending || totalUnfiltered === 0}
              onClick={handleRunAutoShortlist}
            >
              {autoShortlistMutation.isPending ? <Spinner className="size-3.5" /> : <Sparkles className="size-4" />}
              Lọc tự động (≥ 80)
            </Button>

            <BatchResumeUploadDialog campaignId={campaign.id} disabled={archived} />
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {/* Search & Multi-Criteria Filters (US-15) */}
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative min-w-[200px] flex-1">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted-foreground" />
                <Input
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value)
                    setPage(1)
                  }}
                  placeholder={effectiveBlind ? 'Tìm theo mã ẩn danh (CAND-...)...' : 'Tìm theo mã CAND hoặc tên file...'}
                  className="h-9 pl-8 text-sm"
                />
              </div>

              {/* Bộ lọc khoảng điểm + Preset nhanh */}
              <div className="flex items-center gap-1 rounded-md border bg-background px-2 py-1">
                <span className="text-[11px] font-medium text-muted-foreground">Điểm:</span>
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
                  className="h-7 w-14 border-0 px-1 text-xs shadow-none focus-visible:ring-0"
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
                  className="h-7 w-14 border-0 px-1 text-xs shadow-none focus-visible:ring-0"
                />
              </div>

              {/* Trạng thái HITL */}
              <Select
                value={hitlStatusFilter}
                onValueChange={(v) => {
                  setHitlQueueFilter(undefined)
                  setHitlStatusFilter(v)
                  setPage(1)
                }}
              >
                <SelectTrigger className="h-9 w-[170px] text-xs">
                  <SelectValue placeholder="Trạng thái HITL" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">Tất cả trạng thái</SelectItem>
                  <SelectItem value="pending_review">Chờ sơ duyệt</SelectItem>
                  <SelectItem value="proposed_shortlist">Đề xuất Shortlist</SelectItem>
                  <SelectItem value="proposed_reject">Đề xuất Loại</SelectItem>
                  <SelectItem value="final_shortlisted">Đã chốt Shortlist</SelectItem>
                  <SelectItem value="final_rejected">Đã chốt Loại</SelectItem>
                  <SelectItem value="returned_to_pending">Trả lại sơ duyệt</SelectItem>
                </SelectContent>
              </Select>

              {/* Cờ cảnh báo */}
              <Select
                value={flagFilter}
                onValueChange={(v) => {
                  setFlagFilter(v)
                  setPage(1)
                }}
              >
                <SelectTrigger className="h-9 w-[170px] text-xs">
                  <SelectValue placeholder="Cờ cảnh báo" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">Tất cả cờ cảnh báo</SelectItem>
                  <SelectItem value="any">Có bất kỳ cờ nào</SelectItem>
                  <SelectItem value="knockout_failed">Loại Vòng 1 (Gate)</SelectItem>
                  <SelectItem value="date_overlap">Trùng timeline</SelectItem>
                  <SelectItem value="employment_gap">Gap việc làm</SelectItem>
                  <SelectItem value="salary_exceeded">Vượt ngân sách</SelectItem>
                  <SelectItem value="pending_override">Chờ duyệt sửa điểm</SelectItem>
                </SelectContent>
              </Select>

              {/* Kết luận AI */}
              <Select
                value={verdictFilter}
                onValueChange={(v) => {
                  setVerdictFilter(v)
                  setPage(1)
                }}
              >
                <SelectTrigger className="h-9 w-[145px] text-xs">
                  <SelectValue placeholder="Kết luận AI" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">Tất cả AI verdict</SelectItem>
                  <SelectItem value="strong_match">Strong Match</SelectItem>
                  <SelectItem value="potential_match">Potential Match</SelectItem>
                  <SelectItem value="not_fit">Not Fit</SelectItem>
                  <SelectItem value="uncertain">Uncertain</SelectItem>
                </SelectContent>
              </Select>

              {/* Sắp xếp */}
              <Select
                value={`${sortBy}:${sortOrder}`}
                onValueChange={(val) => {
                  const [field, dir] = val.split(':') as [ScreeningSortBy, 'asc' | 'desc']
                  setSortBy(field)
                  setSortOrder(dir)
                  setPage(1)
                }}
              >
                <SelectTrigger className="h-9 w-[165px] text-xs">
                  <ArrowUpDown className="mr-1 size-3.5 text-muted-foreground" />
                  <SelectValue placeholder="Sắp xếp" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="rank:asc">Thứ hạng (#1 → N)</SelectItem>
                  <SelectItem value="overall_score:desc">Tổng điểm cao nhất</SelectItem>
                  <SelectItem value="skill_score:desc">Điểm Kỹ năng cao nhất</SelectItem>
                  <SelectItem value="experience_score:desc">Điểm Kinh nghiệm cao nhất</SelectItem>
                  <SelectItem value="education_score:desc">Điểm Học vấn cao nhất</SelectItem>
                </SelectContent>
              </Select>

              {hasActiveFilters && (
                <Button type="button" variant="ghost" size="sm" className="h-9 text-xs" onClick={resetAllFilters}>
                  <FilterX className="mr-1 size-3.5" /> Xoá lọc
                </Button>
              )}
            </div>

            {/* Preset mức điểm nhanh */}
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-muted-foreground">Lọc nhanh mức điểm:</span>
              {[
                { label: '≥ 80 (Tiềm năng cao)', min: '80', max: '' },
                { label: '65 – 79 (Cân nhắc)', min: '65', max: '79.9' },
                { label: '< 65 (Thấp)', min: '0', max: '64.9' },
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

          {/* Sticky Multi-Select Bulk HITL Bar (US-17 Maker & US-18 Checker) */}
          {selectedIds.length > 0 && !archived && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/40 bg-primary/5 px-3.5 py-2.5 text-xs">
              <div className="flex items-center gap-2">
                <Badge variant="default" className="font-mono">
                  {selectedIds.length} hồ sơ đang chọn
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

                {canCheck && (
                  <>
                    <Button
                      type="button"
                      size="sm"
                      className="h-8 bg-emerald-600 text-xs text-primary-foreground hover:bg-emerald-700"
                      onClick={() => setBulkFinalDecision('FINAL_SHORTLISTED')}
                    >
                      <CheckCircle2 className="mr-1.5 size-3.5" /> Chốt Shortlist
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="destructive"
                      className="h-8 text-xs"
                      onClick={() => setBulkFinalDecision('FINAL_REJECTED')}
                    >
                      <XCircle className="mr-1.5 size-3.5" /> Chốt Loại
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      className="h-8 text-xs"
                      onClick={() => setBulkFinalDecision('RETURN_TO_PENDING')}
                    >
                      <RotateCcw className="mr-1.5 size-3.5" /> Trả lại
                    </Button>
                  </>
                )}
              </div>
            </div>
          )}

          {/* Table / Loading / Empty / Error */}
          {screeningsQuery.isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : screeningsQuery.isError ? (
            <ErrorState
              message={getErrorMessage(screeningsQuery.error, 'Không tải được danh sách ứng viên sàng lọc.')}
              onRetry={() => void screeningsQuery.refetch()}
            />
          ) : !data || items.length === 0 ? (
            <div className="space-y-3">
              <EmptyState
                icon={<Users className="size-6" />}
                title={hasActiveFilters ? 'Không có ứng viên khớp bộ lọc' : 'Chưa có hồ sơ CV nào được tải lên'}
                description={
                  hasActiveFilters
                    ? 'Thử bỏ bớt điều kiện lọc điểm, trạng thái hoặc cờ cảnh báo để xem toàn bộ danh sách.'
                    : 'Tải lên nhiều file PDF/DOCX hoặc 1 file .zip để hệ thống AI tự động ẩn danh, chấm điểm và xếp hạng.'
                }
              />
              {!archived && !hasActiveFilters && (
                <div className="flex justify-center">
                  <BatchResumeUploadDialog campaignId={campaign.id} triggerLabel="Tải lên lô CV đầu tiên" />
                </div>
              )}
            </div>
          ) : (
            <>
              <div className="overflow-x-auto rounded-md border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-10 text-center">
                        <Checkbox
                          checked={allPageSelected}
                          onCheckedChange={toggleSelectAllPage}
                          aria-label="Chọn tất cả hồ sơ trang này"
                        />
                      </TableHead>
                      <TableHead className="w-12 text-center">#</TableHead>
                      <TableHead className="min-w-[170px]">Ứng viên (Ẩn danh)</TableHead>
                      <TableHead className="min-w-[215px]">Điểm 3 trụ cột (+ Lĩnh vực)</TableHead>
                      <TableHead className="w-32">Tổng điểm</TableHead>
                      <TableHead className="min-w-[165px]">Cờ cảnh báo</TableHead>
                      <TableHead className="w-32">Kết luận AI</TableHead>
                      <TableHead className="w-44">Trạng thái HITL</TableHead>
                      <TableHead className="w-32 text-right">Thao tác</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {items.map((row) => {
                      const isChecked = selectedIds.includes(row.id)
                      const isRowFinalized =
                        row.hitlStatus === 'final_shortlisted' || row.hitlStatus === 'final_rejected'
                      const shownFilename = effectiveBlind
                        ? maskFilenameForBlindMode(row.maskedCode, row.originalFilename)
                        : row.originalFilename

                      return (
                        <TableRow
                          key={row.id}
                          className={cn('cursor-pointer hover:bg-muted/40', isChecked && 'bg-primary/5')}
                          onClick={() => openViewer(row.id, 'xai')}
                        >
                          <TableCell className="text-center" onClick={(e) => e.stopPropagation()}>
                            <Checkbox
                              checked={isChecked}
                              onCheckedChange={(checked) => toggleRowSelection(row.id, checked)}
                              aria-label={`Chọn ${row.maskedCode}`}
                            />
                          </TableCell>
                          <TableCell className="text-center font-mono text-xs font-semibold text-muted-foreground">
                            {row.rankPosition ?? '—'}
                          </TableCell>
                          <TableCell>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="font-mono text-sm font-semibold">{row.maskedCode}</span>
                              {row.attachmentCount > 0 && (
                                <Badge variant="secondary" className="h-5 px-1.5 text-[10px]">
                                  +{row.attachmentCount} tệp
                                </Badge>
                              )}
                            </div>
                            <div className="max-w-[200px] truncate font-mono text-[11px] text-muted-foreground">
                              {shownFilename}
                            </div>
                          </TableCell>
                          <TableCell>
                            <div className="grid grid-cols-4 gap-1 font-mono text-[11px] tabular-nums">
                              <div className="rounded border bg-muted/30 px-1.5 py-0.5 text-center" title="Trụ cột 1: Kỹ năng">
                                <div className="text-[9px] text-muted-foreground">KNg</div>
                                <div className="font-semibold">{row.skillScore.toFixed(0)}</div>
                              </div>
                              <div className="rounded border bg-muted/30 px-1.5 py-0.5 text-center" title="Trụ cột 2: Kinh nghiệm">
                                <div className="text-[9px] text-muted-foreground">KNh</div>
                                <div className="font-semibold">{row.experienceScore.toFixed(0)}</div>
                              </div>
                              <div className="rounded border bg-muted/30 px-1.5 py-0.5 text-center" title="Trụ cột 3: Học vấn">
                                <div className="text-[9px] text-muted-foreground">HV</div>
                                <div className="font-semibold">{row.educationScore.toFixed(0)}</div>
                              </div>
                              <div className="rounded border bg-muted/20 px-1.5 py-0.5 text-center" title="Độ phù hợp Lĩnh vực">
                                <div className="text-[9px] text-muted-foreground">DM</div>
                                <div>{row.domainScore.toFixed(0)}</div>
                              </div>
                            </div>
                          </TableCell>
                          <TableCell>
                            <div className="space-y-1">
                              <div className="flex items-center gap-1.5">
                                <span className={cn('text-sm font-bold tabular-nums', formatScoreColor(row.overallScore))}>
                                  {row.overallScore.toFixed(1)}
                                </span>
                                {row.isScoreOverridden && (
                                  <Badge variant="outline" className="h-4 px-1 text-[9px] text-violet-700">
                                    Đã sửa
                                  </Badge>
                                )}
                              </div>
                              {row.hasPendingOverride && row.proposedScore != null && (
                                <div className="font-mono text-[10px] font-medium text-violet-700 dark:text-violet-300">
                                  Đề xuất → {row.proposedScore.toFixed(1)}
                                </div>
                              )}
                              <div className="h-1.5 w-20 overflow-hidden rounded-full bg-muted">
                                <div
                                  className={cn('h-full', formatBarColor(row.overallScore))}
                                  style={{ width: `${Math.max(0, Math.min(100, row.overallScore))}%` }}
                                />
                              </div>
                            </div>
                          </TableCell>
                          <TableCell>
                            {row.warningFlags.length === 0 ? (
                              <Badge
                                variant="outline"
                                className="border-emerald-200 bg-emerald-50 text-[11px] text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300"
                              >
                                <ShieldCheck className="mr-1 size-3" /> Sạch
                              </Badge>
                            ) : (
                              <div className="flex flex-wrap gap-1">
                                {row.warningFlags.map((flagCode) => {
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
                            )}
                          </TableCell>
                          <TableCell>
                            <VerdictBadge verdict={row.verdict} compact />
                          </TableCell>
                          <TableCell>
                            <div className="space-y-0.5">
                              <HitlStatusBadge status={row.hitlStatus} compact />
                              {row.returnedFeedback ? (
                                <div
                                  className="max-w-[175px] truncate text-[10px] text-amber-700 dark:text-amber-400"
                                  title={row.returnedFeedback}
                                >
                                  Góp ý: {row.returnedFeedback}
                                </div>
                              ) : row.finalDecidedByName ? (
                                <div className="truncate text-[10px] text-muted-foreground">
                                  Chốt: {row.finalDecidedByName}
                                </div>
                              ) : row.proposedByName ? (
                                <div className="truncate text-[10px] text-muted-foreground">
                                  Sơ duyệt: {row.proposedByName}
                                </div>
                              ) : null}
                            </div>
                          </TableCell>
                          <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                            <div className="inline-flex items-center gap-1">
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                className="h-8 px-2 text-xs"
                                onClick={() => openViewer(row.id, 'xai')}
                                title="Mở đối chiếu CV gốc & XAI"
                              >
                                <Eye className="mr-1 size-3.5" /> XAI
                              </Button>

                              {!archived && (
                                <DropdownMenu>
                                  <DropdownMenuTrigger asChild>
                                    <Button
                                      type="button"
                                      variant="outline"
                                      size="icon"
                                      className="size-8"
                                      aria-label={`Thao tác HITL cho ${row.maskedCode}`}
                                    >
                                      <MoreHorizontal className="size-4" />
                                    </Button>
                                  </DropdownMenuTrigger>
                                  <DropdownMenuContent align="end" className="w-56">
                                    <DropdownMenuLabel className="font-mono text-xs">{row.maskedCode}</DropdownMenuLabel>
                                    <DropdownMenuSeparator />
                                    {(!isRowFinalized || canCheck) && (
                                      <>
                                        <DropdownMenuItem
                                          onClick={() =>
                                            setProposeModal({ action: 'PROPOSE_SHORTLIST', singleRow: row })
                                          }
                                        >
                                          <Send className="size-4 text-sky-600" /> Đề xuất Shortlist
                                        </DropdownMenuItem>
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
                                    {canCheck && (
                                      <>
                                        <DropdownMenuSeparator />
                                        <DropdownMenuItem onClick={() => openViewer(row.id, 'hitl')}>
                                          <ShieldCheck className="size-4 text-emerald-600" />
                                          {row.hasPendingOverride
                                            ? 'Duyệt sửa điểm & Final Gate'
                                            : 'Mở Cổng Phê duyệt (Final Gate)'}
                                        </DropdownMenuItem>
                                      </>
                                    )}
                                    <DropdownMenuSeparator />
                                    <DropdownMenuItem onClick={() => openViewer(row.id, 'history')}>
                                      Xem lịch sử HITL
                                    </DropdownMenuItem>
                                  </DropdownMenuContent>
                                </DropdownMenu>
                              )}
                            </div>
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              </div>

              <DataPagination
                page={page - 1}
                totalPages={totalPages}
                totalElements={data.total}
                pageSize={PAGE_SIZE}
                onPageChange={(zeroBased) => setPage(zeroBased + 1)}
                itemName="ứng viên"
              />
            </>
          )}
        </CardContent>
      </Card>

      {/* US-16 / US-17 / US-18: Side-by-Side XAI Viewer & HITL Workspace Modal */}
      <ScreeningDetailDialog
        key={`${viewerScreeningId ?? 'closed'}-${viewerInitialTab}`}
        campaignId={campaign.id}
        screeningId={viewerScreeningId}
        candidateIds={pageIds}
        onNavigate={(nextId) => setViewerScreeningId(nextId)}
        open={Boolean(viewerScreeningId)}
        onOpenChange={(isOpen) => {
          if (!isOpen) setViewerScreeningId(null)
        }}
        blindMode={effectiveBlind}
        initialRightTab={viewerInitialTab}
        disabled={archived}
      />

      {/* US-17: Single / Bulk Propose Dialog */}
      <ProposeReviewDialog
        open={proposeModal !== null}
        onOpenChange={(isOpen) => {
          if (!isOpen) setProposeModal(null)
        }}
        action={proposeModal?.action ?? 'PROPOSE_SHORTLIST'}
        targetLabel={
          proposeModal?.singleRow ? proposeModal.singleRow.maskedCode : `${selectedIds.length} hồ sơ đã chọn`
        }
        isPending={singleProposeMutation.isPending || bulkProposeMutation.isPending}
        onSubmitAction={handleSubmitPropose}
      />

      {/* US-18: Bulk Final HITL Decision Dialog (HR Manager / Admin) */}
      <BulkFinalDecisionDialog
        open={bulkFinalDecision !== null}
        onOpenChange={(isOpen) => {
          if (!isOpen) setBulkFinalDecision(null)
        }}
        decision={bulkFinalDecision ?? 'FINAL_SHORTLISTED'}
        count={selectedIds.length}
        isPending={bulkFinalMutation.isPending}
        onSubmitDecision={handleSubmitBulkFinal}
      />
    </div>
  )
}
