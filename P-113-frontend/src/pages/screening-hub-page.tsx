import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { ArrowRight, BriefcaseBusiness, ShieldCheck } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import EmptyState from '@/components/empty-state'
import ErrorState from '@/components/error-state'
import PageHeader from '@/components/page-header'
import CampaignScreeningTab from '@/features/screenings/components/campaign-screening-tab'
import { getErrorMessage } from '@/api/api-error'
import { ROUTES } from '@/constants/routes'
import { useCampaign, useCampaigns } from '@/hooks/use-campaigns'

export default function ScreeningHubPage() {
  const navigate = useNavigate()
  const [selectedCampaignId, setSelectedCampaignId] = useState<string>('')
  const campaignsQuery = useCampaigns({ page: 1, size: 50 })
  const campaigns = campaignsQuery.data?.items ?? []

  const effectiveCampaignId = selectedCampaignId || campaigns[0]?.id || ''
  const detailQuery = useCampaign(effectiveCampaignId)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Sàng lọc CV, XAI & Duyệt HITL"
        description="Bảng xếp hạng ẩn danh (Blind Mode), đối chiếu CV gốc Side-by-Side XAI, sơ duyệt đề xuất và cổng phê duyệt cuối cùng."
        actions={
          effectiveCampaignId ? (
            <Button variant="outline" size="sm" asChild>
              <Link to={ROUTES.campaignDetail(effectiveCampaignId)}>
                Chi tiết đợt tuyển dụng <ArrowRight className="ml-1.5 size-4" />
              </Link>
            </Button>
          ) : undefined
        }
      />

      {campaignsQuery.isLoading ? (
        <div className="space-y-4">
          <Skeleton className="h-14 w-full" />
          <Skeleton className="h-72 w-full" />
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
      ) : (
        <>
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div className="flex items-center gap-2 text-sm font-medium">
                <ShieldCheck className="size-4 text-primary" />
                <span>Đợt tuyển dụng đang xem:</span>
              </div>
              <Select value={effectiveCampaignId} onValueChange={setSelectedCampaignId}>
                <SelectTrigger className="w-full max-w-md">
                  <SelectValue placeholder="Chọn đợt tuyển dụng..." />
                </SelectTrigger>
                <SelectContent>
                  {campaigns.map((c) => (
                    <SelectItem key={c.id} value={c.id}>
                      {c.code} · {c.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </CardContent>
          </Card>

          {detailQuery.isLoading ? (
            <Skeleton className="h-96 w-full" />
          ) : detailQuery.isError || !detailQuery.data ? (
            <ErrorState
              message={getErrorMessage(detailQuery.error, 'Không tải được thông tin đợt tuyển dụng.')}
              onRetry={() => void detailQuery.refetch()}
            />
          ) : (
            <CampaignScreeningTab key={detailQuery.data.id} campaign={detailQuery.data} />
          )}
        </>
      )}
    </div>
  )
}
