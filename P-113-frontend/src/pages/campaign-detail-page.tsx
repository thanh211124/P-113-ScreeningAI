import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { ArrowLeft, CalendarX, FileText, Lock, Trash2, Users } from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import ErrorState from '@/components/error-state'
import CampaignInfoDialog from '@/features/campaigns/components/campaign-info-dialog'
import CampaignStatusBadge from '@/features/campaigns/components/campaign-status-badge'
import JDCriteriaDialog from '@/features/campaigns/components/jd-criteria-dialog'
import JDCriteriaView from '@/features/campaigns/components/jd-criteria-view'
import ReplaceJDDialog from '@/features/campaigns/components/replace-jd-dialog'
import ScoringModePicker from '@/features/campaigns/components/scoring-mode-picker'
import SkillEditor from '@/features/campaigns/components/skill-editor'
import ShortlistReviewTab, { type PipelineStage } from '@/features/screenings/components/shortlist-review-tab'
import {
  CAMPAIGN_STATUS_LABELS,
  JD_SOURCE_LABELS,
  SCORING_MODE_LABELS,
  STATUS_ACTIONS,
} from '@/features/campaigns/campaign-labels'
import { getErrorMessage } from '@/api/api-error'
import { ROUTES } from '@/constants/routes'
import { useCampaign, useDeleteCampaign, useUpdateCampaign } from '@/hooks/use-campaigns'
import { formatDate, formatDateTime } from '@/lib/format'
import type { CampaignStatus, ScoringMode } from '@/types/api'

export default function CampaignDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { data: campaign, isLoading, isError, error, refetch } = useCampaign(id)
  const update = useUpdateCampaign(id)
  const remove = useDeleteCampaign()

  const activeTab = searchParams.get('tab') === 'screenings' ? 'screenings' : 'overview'
  const rawStage = searchParams.get('stage')
  const validStages: PipelineStage[] = ['review', 'approval', 'shortlist', 'rejected']
  const screeningStage: PipelineStage =
    rawStage && validStages.includes(rawStage as PipelineStage) ? (rawStage as PipelineStage) : 'review'

  function handleTabChange(nextTab: string) {
    const next = new URLSearchParams(searchParams)
    if (nextTab === 'screenings') {
      next.set('tab', 'screenings')
    } else {
      next.delete('tab')
      next.delete('stage')
    }
    setSearchParams(next, { replace: true })
  }

  function handleStageChange(nextStage: PipelineStage) {
    const next = new URLSearchParams(searchParams)
    next.set('tab', 'screenings')
    next.set('stage', nextStage)
    setSearchParams(next, { replace: true })
  }

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="h-40" />
        <Skeleton className="h-80" />
      </div>
    )
  }
  if (isError || !campaign) {
    return <ErrorState message={getErrorMessage(error, 'Không tìm thấy đợt tuyển dụng.')} onRetry={() => void refetch()} />
  }

  const archived = campaign.status === 'archived'
  // endDate dạng yyyy-MM-dd → so sánh chuỗi với ngày hôm nay (giờ máy) là đủ.
  const expired = Boolean(campaign.endDate && campaign.endDate < formatDate(new Date(), 'yyyy-MM-dd'))
  const scoringLocked = campaign.isLocked || archived

  function changeStatus(to: CampaignStatus) {
    update.mutate(
      { status: to },
      {
        onSuccess: (c) => toast.success(`Trạng thái mới: ${CAMPAIGN_STATUS_LABELS[c.status]}`),
        onError: (err) => toast.error(getErrorMessage(err)),
      },
    )
  }

  function changeMode(mode: ScoringMode) {
    if (!campaign || mode === campaign.scoringMode) return
    update.mutate(
      { scoringMode: mode },
      {
        onSuccess: () => toast.success(`Đã chuyển sang chế độ ${SCORING_MODE_LABELS[mode]}`),
        onError: (err) => toast.error(getErrorMessage(err)),
      },
    )
  }

  function handleDelete() {
    remove.mutate(id, {
      onSuccess: () => {
        toast.success('Đã xoá đợt tuyển dụng')
        void navigate(ROUTES.campaigns, { replace: true })
      },
      onError: (err) => toast.error(getErrorMessage(err)),
    })
  }

  return (
    <div className="space-y-6">
      <Button variant="ghost" size="sm" asChild>
        <Link to={ROUTES.campaigns}>
          <ArrowLeft /> Danh sách đợt tuyển dụng
        </Link>
      </Button>

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">{campaign.name}</h1>
            <CampaignStatusBadge status={campaign.status} />
            <Badge variant="outline">{SCORING_MODE_LABELS[campaign.scoringMode]}</Badge>
          </div>
          <p className="font-mono text-xs text-muted-foreground">{campaign.code}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <CampaignInfoDialog campaign={campaign} disabled={archived} />
          {STATUS_ACTIONS[campaign.status].map((a) => (
            <Button
              key={a.to}
              size="sm"
              variant={a.to === 'published' ? 'default' : 'outline'}
              disabled={update.isPending}
              onClick={() => changeStatus(a.to)}
            >
              {a.label}
            </Button>
          ))}
          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button size="sm" variant="destructive" disabled={campaign.isLocked || remove.isPending}>
                <Trash2 /> Xoá
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Xoá đợt tuyển dụng?</AlertDialogTitle>
                <AlertDialogDescription>
                  Đợt "{campaign.name}" và JD đi kèm sẽ bị xoá vĩnh viễn. Thao tác này không thể hoàn tác.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Huỷ</AlertDialogCancel>
                <AlertDialogAction variant="destructive" onClick={handleDelete}>
                  {remove.isPending && <Spinner className="size-4" />} Xoá
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>
      </div>

      {expired && campaign.status !== 'draft' && (
        <Alert>
          <CalendarX className="size-4" />
          <AlertTitle>Đợt đã hết hạn ({formatDate(campaign.endDate)})</AlertTitle>
          <AlertDescription>
            Đợt quá ngày kết thúc được tự chuyển sang "Đã đóng". Muốn tuyển tiếp, hãy sửa ngày kết thúc rồi mở lại đợt.
          </AlertDescription>
        </Alert>
      )}

      {campaign.isLocked && (
        <Alert>
          <Lock className="size-4" />
          <AlertTitle>Đợt đã có {campaign.screeningCount} hồ sơ được sàng lọc</AlertTitle>
          <AlertDescription>
            JD và chế độ chấm điểm đã bị khoá để điểm số giữa các ứng viên nhất quán. Đợt không thể xoá, chỉ có thể đóng.
          </AlertDescription>
        </Alert>
      )}

      <Tabs value={activeTab} onValueChange={handleTabChange} className="space-y-6">
        <TabsList>
          <TabsTrigger value="overview" className="gap-1.5">
            <FileText className="size-4" /> Tổng quan & JD
          </TabsTrigger>
          <TabsTrigger value="screenings" className="gap-1.5">
            <Users className="size-4" /> Sàng lọc ứng viên
            <Badge variant="secondary" className="ml-1 h-5 px-1.5 font-mono text-[11px]">
              {campaign.screeningCount}
            </Badge>
          </TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="space-y-6">
          <div className="grid gap-6 lg:grid-cols-3">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Thông tin đợt</CardTitle>
              </CardHeader>
              <CardContent>
                <dl className="space-y-3 text-sm">
                  <div>
                    <dt className="text-xs text-muted-foreground">Mô tả</dt>
                    <dd className="whitespace-pre-line">{campaign.description || '—'}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-muted-foreground">Thời gian</dt>
                    <dd>
                      {formatDate(campaign.startDate)} → {formatDate(campaign.endDate)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-muted-foreground">Người tạo</dt>
                    <dd>{campaign.createdByName || '—'}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-muted-foreground">Tạo lúc / Cập nhật</dt>
                    <dd>
                      {formatDateTime(campaign.createdAt)} / {formatDateTime(campaign.updatedAt)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-muted-foreground">Hồ sơ đã sàng lọc</dt>
                    <dd>{campaign.screeningCount}</dd>
                  </div>
                </dl>
              </CardContent>
            </Card>

            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle className="text-base">Chế độ chấm điểm</CardTitle>
                <CardDescription>
                  {scoringLocked ? 'Đã khoá — không thể đổi chế độ.' : 'Đổi chế độ sẽ cập nhật trọng số chấm điểm ngay.'}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <ScoringModePicker value={campaign.scoringMode} onChange={changeMode} disabled={scoringLocked || update.isPending} />
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
              <div className="space-y-1.5">
                <CardTitle className="text-base">Job Description · {campaign.job.code}</CardTitle>
                <CardDescription>
                  Nguồn: {JD_SOURCE_LABELS[campaign.jdSourceType]}
                  {campaign.jdSourceFilename ? ` (${campaign.jdSourceFilename})` : ''}
                  {campaign.job.editedByRecruiter ? ' · đã được chỉnh sửa thủ công' : ''}
                </CardDescription>
              </div>
              <div className="flex flex-wrap gap-2">
                <JDCriteriaDialog campaign={campaign} disabled={scoringLocked} />
                <ReplaceJDDialog campaignId={campaign.id} disabled={scoringLocked} />
              </div>
            </CardHeader>
            <CardContent>
              <Tabs defaultValue="criteria">
                <TabsList>
                  <TabsTrigger value="criteria">Tiêu chí đã bóc tách</TabsTrigger>
                  <TabsTrigger value="raw">Văn bản gốc</TabsTrigger>
                </TabsList>
                <TabsContent value="criteria" className="pt-3">
                  <JDCriteriaView
                    criteria={campaign.job}
                    skillsSlot={
                      <SkillEditor
                        // remount khi dữ liệu server đổi để bản nháp không giữ giá trị cũ
                        key={campaign.updatedAt}
                        campaignId={campaign.id}
                        mandatory={campaign.job.mandatorySkills}
                        preferred={campaign.job.preferredSkills}
                        evidence={campaign.job.skillEvidence}
                        disabled={scoringLocked}
                      />
                    }
                  />
                </TabsContent>
                <TabsContent value="raw" className="pt-3">
                  <pre className="max-h-[32rem] overflow-auto whitespace-pre-wrap rounded-lg border bg-muted/30 p-4 font-sans text-sm">
                    {campaign.job.rawText}
                  </pre>
                </TabsContent>
              </Tabs>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="screenings">
          <ShortlistReviewTab
            key={campaign.id}
            campaign={campaign}
            stage={screeningStage}
            onStageChange={handleStageChange}
            showUploadAction
          />
        </TabsContent>
      </Tabs>
    </div>
  )
}
