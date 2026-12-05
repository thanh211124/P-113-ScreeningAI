import { Link, useNavigate, useSearchParams } from 'react-router'
import { BriefcaseBusiness, FileText } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import EmptyState from '@/components/empty-state'
import ErrorState from '@/components/error-state'
import BatchResumeUploadDialog from '@/features/screenings/components/batch-resume-upload-dialog'
import ShortlistReviewTab, { type PipelineStage } from '@/features/screenings/components/shortlist-review-tab'
import { getErrorMessage } from '@/api/api-error'
import { isAdmin, isHRManager } from '@/constants/roles'
import { ROUTES } from '@/constants/routes'
import { useAuth } from '@/hooks/use-auth'
import { useCampaign, useCampaigns } from '@/hooks/use-campaigns'

const VALID_STAGES: PipelineStage[] = ['review', 'approval', 'shortlist', 'rejected']

function parseStage(raw: string | null): PipelineStage | undefined {
  if (!raw) return undefined
  return VALID_STAGES.includes(raw as PipelineStage) ? (raw as PipelineStage) : undefined
}

export default function ScreeningHubPage() {
  const { user } = useAuth()
  const canCheck = isHRManager(user?.role) || isAdmin(user?.role)
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  const campaignsQuery = useCampaigns({ page: 1, size: 50 })
  const campaigns = campaignsQuery.data?.items ?? []

  const requestedId = searchParams.get('campaignId') ?? ''
  const validRequested = campaigns.some((c) => c.id === requestedId) ? requestedId : ''
  const defaultCampaignId = campaigns.find((c) => c.status === 'published')?.id ?? campaigns[0]?.id ?? ''
  const effectiveCampaignId = validRequested || defaultCampaignId

  const rawRequestedStage = parseStage(searchParams.get('stage'))
  const requestedStage = !canCheck && rawRequestedStage === 'shortlist' ? 'review' : rawRequestedStage
  const detailQuery = useCampaign(effectiveCampaignId)

  function handleSelectCampaign(nextId: string) {
    const next = new URLSearchParams(searchParams)
    next.set('campaignId', nextId)
    next.delete('stage')
    setSearchParams(next, { replace: true })
  }

  function handleStageChange(stage: PipelineStage) {
    const next = new URLSearchParams(searchParams)
    if (effectiveCampaignId) next.set('campaignId', effectiveCampaignId)
    next.set('stage', stage)
    setSearchParams(next, { replace: true })
  }

  return (
    <div className="space-y-5">
      {/* Header gọn 1 tầng: Tiêu đề + Chọn đợt tuyển dụng + Hành động nhanh */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b pb-4">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">
            {canCheck ? 'Shortlist & Duyệt hồ sơ' : 'Sàng lọc & Đề xuất Shortlist'}
          </h1>
          <p className="text-sm text-muted-foreground">
            {canCheck
              ? 'Sàng lọc ẩn danh, đối chiếu CV (XAI), phê duyệt Shortlist và chuyển ứng viên sang vòng phỏng vấn.'
              : 'Xem CV ở chế độ ẩn danh, đối chiếu dẫn chứng AI (XAI) và đề xuất ứng viên phù hợp trình HR Manager duyệt Shortlist.'}
          </p>
        </div>

        {campaigns.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <Select value={effectiveCampaignId} onValueChange={handleSelectCampaign}>
              <SelectTrigger className="h-9 w-[280px] sm:w-[320px]" aria-label="Chọn đợt tuyển dụng">
                <SelectValue placeholder="Chọn đợt tuyển dụng..." />
              </SelectTrigger>
              <SelectContent position="popper" sideOffset={4} align="start" className="max-h-72">
                {campaigns.map((c) => (
                  <SelectItem key={c.id} value={c.id}>
                    <span className="font-mono text-xs text-muted-foreground">{c.code}</span> · {c.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            {effectiveCampaignId && (
              <>
                <BatchResumeUploadDialog
                  campaignId={effectiveCampaignId}
                  disabled={detailQuery.data?.status === 'archived'}
                  triggerLabel="Tải lên CV"
                />
                <Button variant="outline" size="sm" className="h-9" asChild>
                  <Link to={ROUTES.campaignDetail(effectiveCampaignId)}>
                    <FileText className="mr-1.5 size-4" /> Xem JD
                  </Link>
                </Button>
              </>
            )}
          </div>
        )}
      </div>

      {campaignsQuery.isLoading ? (
        <div className="space-y-4">
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-80 w-full" />
        </div>
      ) : campaignsQuery.isError ? (
        <ErrorState
          message={getErrorMessage(campaignsQuery.error, 'Không tải được danh sách đợt tuyển dụng.')}
          onRetry={() => void campaignsQuery.refetch()}
        />
      ) : campaigns.length === 0 ? (
        <EmptyState
          icon={<BriefcaseBusiness className="size-6" />}
          title="Chưa có đợt tuyển dụng nào"
          description="Hãy tạo đợt tuyển dụng và tải JD lên trước khi bắt đầu sàng lọc CV."
          actionLabel="Tạo đợt tuyển dụng mới"
          onAction={() => void navigate(ROUTES.campaignNew)}
        />
      ) : detailQuery.isLoading ? (
        <Skeleton className="h-96 w-full" />
      ) : detailQuery.isError || !detailQuery.data ? (
        <ErrorState
          message={getErrorMessage(detailQuery.error, 'Không tải được thông tin đợt tuyển dụng.')}
          onRetry={() => void detailQuery.refetch()}
        />
      ) : (
        <ShortlistReviewTab
          key={detailQuery.data.id}
          campaign={detailQuery.data}
          stage={requestedStage ?? 'review'}
          onStageChange={handleStageChange}
        />
      )}
    </div>
  )
}
