import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { BriefcaseBusiness, Plus, Search } from 'lucide-react'
import { getCampaign } from '@/api/campaigns'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import DataPagination from '@/components/data-pagination'
import EmptyState from '@/components/empty-state'
import ErrorState from '@/components/error-state'
import PageHeader from '@/components/page-header'
import CampaignStatusBadge from '@/features/campaigns/components/campaign-status-badge'
import {
  CAMPAIGN_STATUS_FILTERS,
  CAMPAIGN_STATUS_LABELS,
  JD_SOURCE_LABELS,
  SCORING_MODE_LABELS,
} from '@/features/campaigns/campaign-labels'
import { getErrorMessage } from '@/api/api-error'
import { QUERY_KEYS } from '@/constants/query-keys'
import { ROUTES } from '@/constants/routes'
import { useCampaigns } from '@/hooks/use-campaigns'
import { useDebounce } from '@/hooks/use-debounce'
import { formatDate, formatRelativeTime } from '@/lib/format'
import type { CampaignStatus, ScoringMode } from '@/types/api'

const PAGE_SIZE = 10
const ALL = 'all'

export default function CampaignsPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<CampaignStatus | typeof ALL>(ALL)
  const [mode, setMode] = useState<ScoringMode | typeof ALL>(ALL)
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const q = useDebounce(search.trim(), 300)

  const params = {
    status: status === ALL ? undefined : status,
    scoringMode: mode === ALL ? undefined : mode,
    q: q || undefined,
    page: page + 1,
    size: PAGE_SIZE,
  }
  const { data, isLoading, isError, error, refetch, isFetching } = useCampaigns(params)
  const hasFilter = status !== ALL || mode !== ALL || Boolean(q)

  function goCreate() {
    void navigate(ROUTES.campaignNew)
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Đợt tuyển dụng"
        description="Quản lý các đợt tuyển dụng, JD và chế độ chấm điểm CV."
        actions={
          <Button asChild>
            <Link to={ROUTES.campaignNew}>
              <Plus /> Tạo đợt tuyển dụng
            </Link>
          </Button>
        }
      />

      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <Tabs
          value={status}
          onValueChange={(v) => {
            setStatus(v as CampaignStatus | typeof ALL)
            setPage(0)
          }}
        >
          <TabsList>
            <TabsTrigger value={ALL}>Tất cả</TabsTrigger>
            {CAMPAIGN_STATUS_FILTERS.map((s) => (
              <TabsTrigger key={s} value={s}>
                {CAMPAIGN_STATUS_LABELS[s]}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(0)
              }}
              placeholder="Tìm theo tên, mã, chức danh…"
              className="pl-8 sm:w-72"
            />
          </div>
          <Select
            value={mode}
            onValueChange={(v) => {
              setMode(v as ScoringMode | typeof ALL)
              setPage(0)
            }}
          >
            <SelectTrigger className="sm:w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>Mọi chế độ chấm</SelectItem>
              <SelectItem value="experienced">{SCORING_MODE_LABELS.experienced}</SelectItem>
              <SelectItem value="ojt">{SCORING_MODE_LABELS.ojt}</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      {isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-14" />
          ))}
        </div>
      ) : isError ? (
        <ErrorState message={getErrorMessage(error)} onRetry={() => void refetch()} />
      ) : !data || data.items.length === 0 ? (
        hasFilter ? (
          <EmptyState title="Không có đợt tuyển dụng phù hợp" description="Thử đổi bộ lọc hoặc từ khoá tìm kiếm." />
        ) : (
          <EmptyState
            icon={<BriefcaseBusiness className="size-6" />}
            title="Chưa có đợt tuyển dụng nào"
            description="Tạo đợt đầu tiên bằng cách tải lên JD và chọn chế độ chấm điểm."
            actionLabel="Tạo đợt tuyển dụng"
            onAction={goCreate}
          />
        )
      ) : (
        <Card className="py-0">
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table className={isFetching ? 'opacity-60 transition-opacity' : undefined}>
                <TableHeader>
                  <TableRow>
                    <TableHead>Đợt tuyển dụng</TableHead>
                    <TableHead>Phòng ban / JD</TableHead>
                    <TableHead>Chế độ chấm</TableHead>
                    <TableHead>Trạng thái</TableHead>
                    <TableHead>Thời gian</TableHead>
                    <TableHead>Cập nhật</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.items.map((c) => (
                    <TableRow
                      key={c.id}
                      className="cursor-pointer"
                      onMouseEnter={() => {
                        void queryClient.prefetchQuery({
                          queryKey: QUERY_KEYS.campaign(c.id),
                          queryFn: () => getCampaign(c.id),
                        })
                      }}
                      onClick={() => void navigate(ROUTES.campaignDetail(c.id))}
                    >
                      <TableCell>
                        <Link
                          to={ROUTES.campaignDetail(c.id)}
                          className="font-medium hover:underline"
                          onClick={(e) => e.stopPropagation()}
                        >
                          {c.name}
                        </Link>
                        <div className="font-mono text-xs text-muted-foreground">{c.code}</div>
                      </TableCell>
                      <TableCell>
                        <div className="max-w-64 truncate">{c.department}</div>
                        <div className="text-xs text-muted-foreground">
                          {JD_SOURCE_LABELS[c.jdSourceType]} · {c.mandatorySkillCount} kỹ năng bắt buộc
                        </div>
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline">{SCORING_MODE_LABELS[c.scoringMode]}</Badge>
                      </TableCell>
                      <TableCell>
                        <CampaignStatusBadge status={c.status} />
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                        {c.startDate || c.endDate ? `${formatDate(c.startDate)} → ${formatDate(c.endDate)}` : '—'}
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                        {formatRelativeTime(c.updatedAt)}
                        {c.createdByName && <div>bởi {c.createdByName}</div>}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <DataPagination
              className="px-4 pb-4"
              page={page}
              pageSize={PAGE_SIZE}
              totalElements={data.total}
              totalPages={Math.ceil(data.total / PAGE_SIZE)}
              onPageChange={setPage}
              itemName="đợt tuyển dụng"
            />
          </CardContent>
        </Card>
      )}
    </div>
  )
}
