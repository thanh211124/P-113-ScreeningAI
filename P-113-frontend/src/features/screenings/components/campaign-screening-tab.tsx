import { useState } from 'react'
import {
  AlertTriangle,
  Eye,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Star,
  Users,
} from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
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
import ScreeningDetailDialog from '@/features/screenings/components/screening-detail-dialog'
import VerdictBadge from '@/features/screenings/components/verdict-badge'
import {
  BATCH_CONTEXT_MODE_LABELS,
  formatBarColor,
  formatScoreColor,
  getBatchContextBadgeMeta,
} from '@/features/screenings/screening-labels'
import { getErrorMessage } from '@/api/api-error'
import { useDebounce } from '@/hooks/use-debounce'
import { useAutoShortlist, useScreenings, useToggleShortlist } from '@/hooks/use-screenings'
import { cn } from '@/lib/utils'
import type { AIVerdict, CampaignDetail, ScreeningListParams, ScreeningSummary } from '@/types/api'

const PAGE_SIZE = 15

interface CampaignScreeningTabProps {
  campaign: CampaignDetail
}

export default function CampaignScreeningTab({ campaign }: CampaignScreeningTabProps) {
  const [search, setSearch] = useState('')
  const [verdictFilter, setVerdictFilter] = useState<string>('all')
  const [shortlistFilter, setShortlistFilter] = useState<string>('all')
  const [gateFilter, setGateFilter] = useState<string>('all')
  const [batchContextFilter, setBatchContextFilter] = useState<string>('all')
  const [page, setPage] = useState(1)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [togglingId, setTogglingId] = useState<string | null>(null)

  const debouncedSearch = useDebounce(search, 300)
  const archived = campaign.status === 'archived'

  const queryParams = {
    q: debouncedSearch.trim() || undefined,
    verdict: verdictFilter === 'all' ? undefined : (verdictFilter as AIVerdict),
    isShortlisted: shortlistFilter === 'all' ? undefined : shortlistFilter === 'true',
    knockoutPassed: gateFilter === 'all' ? undefined : gateFilter === 'true',
    batchContextStatus:
      batchContextFilter === 'all'
        ? undefined
        : (batchContextFilter as NonNullable<ScreeningListParams['batchContextStatus']>),
    page,
    size: PAGE_SIZE,
  }

  const screeningsQuery = useScreenings(campaign.id, queryParams)
  const toggleMutation = useToggleShortlist(campaign.id)
  const autoShortlistMutation = useAutoShortlist(campaign.id)

  const data = screeningsQuery.data
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1

  function handleQuickToggle(row: ScreeningSummary, checked: boolean) {
    setTogglingId(row.id)
    toggleMutation.mutate(
      { screeningId: row.id, input: { isShortlisted: checked } },
      {
        onSuccess: (updated) => {
          toast.success(
            updated.isShortlisted
              ? `Đã thêm ${updated.maskedCode} vào Shortlist`
              : `Đã gỡ ${updated.maskedCode} khỏi Shortlist`,
          )
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể cập nhật trạng thái Shortlist.')),
        onSettled: () => setTogglingId(null),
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

  return (
    <div className="space-y-6">
      {/* KPI Strip */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-muted-foreground">Tổng hồ sơ</div>
            <div className="mt-1 text-2xl font-bold tabular-nums">{data?.total ?? campaign.screeningCount}</div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center gap-1 text-xs text-emerald-700 dark:text-emerald-400">
              <Star className="size-3.5 fill-current" /> Shortlisted
            </div>
            <div className="mt-1 text-2xl font-bold tabular-nums text-emerald-600 dark:text-emerald-400">
              {data?.shortlistedCount ?? 0}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-muted-foreground">Strong Match (≥ 80)</div>
            <div className="mt-1 text-2xl font-bold tabular-nums text-emerald-600 dark:text-emerald-400">
              {data?.strongMatchCount ?? 0}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-muted-foreground">Potential (65–79)</div>
            <div className="mt-1 text-2xl font-bold tabular-nums text-amber-600 dark:text-amber-400">
              {data?.potentialMatchCount ?? 0}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-muted-foreground">Not Fit / Loại cứng</div>
            <div className="mt-1 text-2xl font-bold tabular-nums text-rose-600 dark:text-rose-400">
              {data?.notFitCount ?? 0}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Leaderboard Card */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <CardTitle className="text-base">Bảng xếp hạng sàng lọc ứng viên (Unbiased Leaderboard)</CardTitle>
            <CardDescription>
              Danh tính ứng viên được mã hoá bằng <code className="font-mono text-xs">maskedCode</code> để chống thiên
              kiến; thông tin liên hệ chỉ mở khoá khi ứng viên được duyệt vào Shortlist.
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={archived || autoShortlistMutation.isPending || (data?.total ?? 0) === 0}
              onClick={handleRunAutoShortlist}
            >
              {autoShortlistMutation.isPending ? <Spinner className="size-3.5" /> : <Sparkles className="size-4" />}
              Lọc tự động (≥ 80)
            </Button>
            <BatchResumeUploadDialog campaignId={campaign.id} disabled={archived} />
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {/* Search & Filters */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative min-w-[220px] flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted-foreground" />
              <Input
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setPage(1)
                }}
                placeholder="Tìm theo mã ứng viên (CAND-...) hoặc tên file..."
                className="h-9 pl-8 text-sm"
              />
            </div>

            <Select
              value={verdictFilter}
              onValueChange={(v) => {
                setVerdictFilter(v)
                setPage(1)
              }}
            >
              <SelectTrigger className="h-9 w-[170px] text-xs">
                <SelectValue placeholder="Kết luận AI" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Tất cả kết luận</SelectItem>
                <SelectItem value="strong_match">Strong Match</SelectItem>
                <SelectItem value="potential_match">Potential Match</SelectItem>
                <SelectItem value="not_fit">Not Fit</SelectItem>
                <SelectItem value="uncertain">Uncertain</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={shortlistFilter}
              onValueChange={(v) => {
                setShortlistFilter(v)
                setPage(1)
              }}
            >
              <SelectTrigger className="h-9 w-[160px] text-xs">
                <SelectValue placeholder="Shortlist" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Tất cả Shortlist</SelectItem>
                <SelectItem value="true">Đã vào Shortlist</SelectItem>
                <SelectItem value="false">Chưa vào Shortlist</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={gateFilter}
              onValueChange={(v) => {
                setGateFilter(v)
                setPage(1)
              }}
            >
              <SelectTrigger className="h-9 w-[165px] text-xs">
                <SelectValue placeholder="Vòng 1 (Gate)" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Tất cả Vòng 1</SelectItem>
                <SelectItem value="true">Đạt Vòng 1 (Pass)</SelectItem>
                <SelectItem value="false">Loại Vòng 1 (Fail)</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={batchContextFilter}
              onValueChange={(v) => {
                setBatchContextFilter(v)
                setPage(1)
              }}
            >
              <SelectTrigger className="h-9 w-[175px] text-xs">
                <SelectValue placeholder="Điều kiện batch" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Tất cả Batch Context</SelectItem>
                <SelectItem value="matched">Đạt điều kiện batch</SelectItem>
                <SelectItem value="unmatched">Chưa đạt điều kiện batch</SelectItem>
                <SelectItem value="unverified">Chưa xác minh</SelectItem>
              </SelectContent>
            </Select>
          </div>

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
          ) : !data || data.items.length === 0 ? (
            <div className="space-y-3">
              <EmptyState
                icon={<Users className="size-6" />}
                title={
                  debouncedSearch ||
                  verdictFilter !== 'all' ||
                  shortlistFilter !== 'all' ||
                  gateFilter !== 'all' ||
                  batchContextFilter !== 'all'
                    ? 'Không có ứng viên khớp bộ lọc'
                    : 'Chưa có hồ sơ CV nào được tải lên'
                }
                description={
                  debouncedSearch ||
                  verdictFilter !== 'all' ||
                  shortlistFilter !== 'all' ||
                  gateFilter !== 'all' ||
                  batchContextFilter !== 'all'
                    ? 'Thử bỏ bớt điều kiện lọc để xem toàn bộ ứng viên trong đợt.'
                    : 'Tải lên nhiều file PDF/DOCX hoặc 1 file .zip để hệ thống AI tự động ẩn danh, chấm điểm và xếp hạng.'
                }
              />
              {!archived &&
                !debouncedSearch &&
                verdictFilter === 'all' &&
                shortlistFilter === 'all' &&
                gateFilter === 'all' &&
                batchContextFilter === 'all' && (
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
                      <TableHead className="w-14 text-center">#</TableHead>
                      <TableHead>Ứng viên (Ẩn danh)</TableHead>
                      <TableHead className="w-32">Vòng 1 (Gate)</TableHead>
                      <TableHead className="min-w-[200px]">Điểm 4 trụ cột (Kỹ / KN / HV / DM)</TableHead>
                      <TableHead className="w-32">Tổng điểm</TableHead>
                      <TableHead className="w-36">Kết luận AI</TableHead>
                      <TableHead className="w-28 text-center">Shortlist</TableHead>
                      <TableHead className="w-24 text-right">Chi tiết</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.items.map((row) => (
                      <TableRow
                        key={row.id}
                        className="cursor-pointer hover:bg-muted/40"
                        onClick={() => setSelectedId(row.id)}
                      >
                        <TableCell className="text-center font-mono text-xs font-semibold text-muted-foreground">
                          {row.rankPosition ?? '—'}
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-sm font-semibold">{row.maskedCode}</span>
                            {row.attachmentCount > 0 && (
                              <Badge variant="secondary" className="h-5 px-1.5 text-[10px]">
                                +{row.attachmentCount} chứng chỉ
                              </Badge>
                            )}
                            {row.hasAnomalies && (
                              <span title="Phát hiện cảnh báo bất thường timeline / ngân sách">
                                <AlertTriangle className="size-3.5 text-amber-500" />
                              </span>
                            )}
                          </div>
                          <div className="max-w-[240px] truncate text-xs text-muted-foreground">
                            {row.originalFilename}
                          </div>
                        </TableCell>
                        <TableCell>
                          {row.knockoutPassed ? (
                            <Badge
                              variant="outline"
                              className="border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300"
                            >
                              <ShieldCheck className="mr-1 size-3" /> Pass
                            </Badge>
                          ) : (
                            <Badge
                              variant="outline"
                              title={row.knockoutReasons.join(' | ')}
                              className="border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300"
                            >
                              <ShieldAlert className="mr-1 size-3" /> Fail ({row.knockoutReasons.length})
                            </Badge>
                          )}
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center gap-2 font-mono text-xs tabular-nums">
                            <span title="Kỹ năng (Skills)">S:{row.skillScore.toFixed(0)}</span>
                            <span className="text-muted-foreground">/</span>
                            <span title="Kinh nghiệm (Experience)">E:{row.experienceScore.toFixed(0)}</span>
                            <span className="text-muted-foreground">/</span>
                            <span title="Học vấn (Education)">Ed:{row.educationScore.toFixed(0)}</span>
                            <span className="text-muted-foreground">/</span>
                            <span title="Lĩnh vực (Domain)">D:{row.domainScore.toFixed(0)}</span>
                          </div>
                        </TableCell>
                        <TableCell>
                          <div className="space-y-1">
                            <div className={cn('text-sm font-bold tabular-nums', formatScoreColor(row.overallScore))}>
                              {row.overallScore.toFixed(1)}
                            </div>
                            <div className="h-1.5 w-20 overflow-hidden rounded-full bg-muted">
                              <div
                                className={cn('h-full', formatBarColor(row.overallScore))}
                                style={{ width: `${Math.max(0, Math.min(100, row.overallScore))}%` }}
                              />
                            </div>
                          </div>
                        </TableCell>
                        <TableCell>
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
                          </div>
                        </TableCell>
                        <TableCell className="text-center" onClick={(e) => e.stopPropagation()}>
                          <div className="inline-flex items-center justify-center">
                            <Switch
                              checked={row.isShortlisted}
                              disabled={archived || togglingId === row.id}
                              onCheckedChange={(checked) => handleQuickToggle(row, checked)}
                              aria-label={`Shortlist ${row.maskedCode}`}
                            />
                          </div>
                        </TableCell>
                        <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                          <Button variant="ghost" size="sm" onClick={() => setSelectedId(row.id)}>
                            <Eye className="mr-1 size-3.5" /> Xem
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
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

      {/* Split-View Evaluation Detail Modal */}
      <ScreeningDetailDialog
        campaignId={campaign.id}
        screeningId={selectedId}
        open={Boolean(selectedId)}
        onOpenChange={(isOpen) => {
          if (!isOpen) setSelectedId(null)
        }}
        disabled={archived}
      />
    </div>
  )
}
