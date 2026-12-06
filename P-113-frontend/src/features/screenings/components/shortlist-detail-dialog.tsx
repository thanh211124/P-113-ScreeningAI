import { useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  History,
  Maximize2,
  Minimize2,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  ThumbsDown,
} from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import ErrorState from '@/components/error-state'
import type { PipelineStage } from '@/features/screenings/components/shortlist-review-tab'
import CvDocumentPane from '@/features/screenings/components/cv-document-pane'
import DraftOverrideForm from '@/features/screenings/components/draft-override-form'
import HitlFinalGatePanel from '@/features/screenings/components/hitl-final-gate-panel'
import HitlHistoryTimeline from '@/features/screenings/components/hitl-history-timeline'
import HitlStatusBadge from '@/features/screenings/components/hitl-status-badge'
import ProposeReviewDialog from '@/features/screenings/components/propose-review-dialog'
import VerdictBadge from '@/features/screenings/components/verdict-badge'
import XaiAnalysisPane from '@/features/screenings/components/xai-analysis-pane'
import {
  BATCH_CONTEXT_MODE_LABELS,
  formatScoreColor,
  getBatchContextBadgeMeta,
} from '@/features/screenings/screening-labels'
import { getErrorMessage } from '@/api/api-error'
import { isAdmin, isHRManager } from '@/constants/roles'
import { useAuth } from '@/hooks/use-auth'
import { useProposeScreening, useScreeningDetail } from '@/hooks/use-screenings'
import { cn } from '@/lib/utils'
import type { ProposeReviewFormInput } from '@/lib/validation'
import type { ProposeAction } from '@/types/api'

interface ScreeningDetailDialogProps {
  campaignId: string
  screeningId: string | null
  candidateIds?: string[]
  onNavigate?: (nextScreeningId: string) => void
  open: boolean
  onOpenChange: (open: boolean) => void
  blindMode?: boolean
  initialRightTab?: 'xai' | 'hitl' | 'history'
  disabled?: boolean
  onGoToStage?: (stage: PipelineStage) => void
}

export default function ScreeningDetailDialog({
  campaignId,
  screeningId,
  candidateIds = [],
  onNavigate,
  open,
  onOpenChange,
  blindMode = true,
  initialRightTab = 'xai',
  disabled = false,
  onGoToStage,
}: ScreeningDetailDialogProps) {
  const { user } = useAuth()
  const canCheck = isHRManager(user?.role) || isAdmin(user?.role)

  const [leftTab, setLeftTab] = useState<'original' | 'anonymized'>('original')
  const [rightTab, setRightTab] = useState<'xai' | 'hitl' | 'history'>(initialRightTab)
  const [activeQuote, setActiveQuote] = useState<string | null>(null)
  const [expanded, setExpanded] = useState(false)
  const [proposeAction, setProposeAction] = useState<ProposeAction | null>(null)

  const detailQuery = useScreeningDetail(campaignId, open ? screeningId : null, false)
  const proposeMutation = useProposeScreening(campaignId)
  const detail = detailQuery.data

  const canPreviewDocument = Boolean(detail?.s3Key)
  const effectiveLeftTab: 'original' | 'anonymized' = canPreviewDocument ? leftTab : 'anonymized'

  const currentIdx = screeningId ? candidateIds.indexOf(screeningId) : -1
  const prevId = currentIdx > 0 ? candidateIds[currentIdx - 1] : null
  const nextId = currentIdx >= 0 && currentIdx < candidateIds.length - 1 ? candidateIds[currentIdx + 1] : null

  function handleDialogOpenChange(nextOpen: boolean) {
    if (!nextOpen) {
      setActiveQuote(null)
      setProposeAction(null)
      setRightTab(initialRightTab)
      setLeftTab('original')
    }
    onOpenChange(nextOpen)
  }

  function handleNavigateTo(targetId: string | null) {
    if (!targetId || !onNavigate) return
    setActiveQuote(null)
    onNavigate(targetId)
  }

  function handleSelectQuote(quote: string) {
    setActiveQuote((prev) => (prev === quote ? null : quote))
    setLeftTab('anonymized')
  }

  function handleSubmitPropose(values: ProposeReviewFormInput) {
    if (!detail) return
    proposeMutation.mutate(
      { screeningId: detail.id, input: { action: values.action, reason: values.reason || undefined } },
      {
        onSuccess: () => {
          toast.success(
            values.action === 'PROPOSE_SHORTLIST'
              ? `Đã đề xuất Shortlist cho ${detail.maskedCode} → Chờ HR duyệt.`
              : `Đã đề xuất Loại cho ${detail.maskedCode} → Chờ HR duyệt.`,
            {
              action: onGoToStage
                ? {
                    label: 'Xem Chờ HR duyệt',
                    onClick: () => {
                      handleDialogOpenChange(false)
                      onGoToStage('approval')
                    },
                  }
                : undefined,
            },
          )
          setProposeAction(null)
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể gửi sơ duyệt hồ sơ.')),
      },
    )
  }

  const isFinalized =
    detail?.hitlStatus === 'final_shortlisted' || detail?.hitlStatus === 'final_rejected'
  const canMakerPropose = !disabled && !isFinalized

  return (
    <>
      <Dialog open={open} onOpenChange={handleDialogOpenChange}>
        <DialogContent
          className={cn(
            'flex flex-col gap-0 overflow-hidden p-0 transition-all',
            expanded ? 'h-[96vh] max-w-[98vw] sm:max-w-[98vw]' : 'h-[92vh] max-w-[96vw] sm:max-w-7xl',
          )}
        >
          {/* Header gọn */}
          <DialogHeader className="shrink-0 border-b px-6 py-3.5">
            {detail ? (
              <div className="flex flex-wrap items-center justify-between gap-3 pr-8">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {detail.rankPosition != null && (
                      <Badge variant="secondary" className="font-mono">
                        #{detail.rankPosition}
                      </Badge>
                    )}
                    <DialogTitle className="text-lg">
                      {detail.candidatePii ? (
                        <>
                          <span>{detail.candidatePii.fullName}</span>
                          <span className="ml-2 font-mono text-xs font-normal text-muted-foreground">
                            {detail.maskedCode}
                          </span>
                        </>
                      ) : (
                        <span className="font-mono">{detail.maskedCode}</span>
                      )}
                    </DialogTitle>
                    <VerdictBadge verdict={detail.verdict} compact />
                    <HitlStatusBadge status={detail.hitlStatus} compact />
                    {detail.batchContextStatus && (() => {
                      const meta = getBatchContextBadgeMeta(detail.batchContextStatus, detail.batchContextMode)
                      const modeText = detail.batchContextMode
                        ? BATCH_CONTEXT_MODE_LABELS[detail.batchContextMode]
                        : ''
                      const tip = [meta.label, modeText, detail.batchContextNote].filter(Boolean).join(' · ')
                      return (
                        <Badge
                          variant="outline"
                          title={tip}
                          className={cn('text-[11px] font-medium', meta.className)}
                        >
                          {meta.shortLabel}
                        </Badge>
                      )
                    })()}
                    {detail.hasPendingOverride && (
                      <Badge
                        variant="outline"
                        className="border-violet-200 bg-violet-50 text-[11px] text-violet-700 dark:border-violet-900 dark:bg-violet-950/50 dark:text-violet-300"
                      >
                        Sửa điểm → {detail.proposedScore?.toFixed(1)}
                      </Badge>
                    )}
                  </div>
                  <DialogDescription className="sr-only">
                    Chi tiết đánh giá ứng viên {detail.maskedCode}
                  </DialogDescription>
                </div>

                <div className="flex items-center gap-3">
                  {onNavigate && candidateIds.length > 1 && currentIdx >= 0 && (
                    <div className="flex items-center gap-1 rounded-md border px-1 py-0.5 text-xs">
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="size-7"
                        disabled={!prevId}
                        onClick={() => handleNavigateTo(prevId)}
                        title="Ứng viên trước"
                      >
                        <ChevronLeft className="size-4" />
                      </Button>
                      <span className="px-1.5 font-mono text-[11px] text-muted-foreground">
                        {currentIdx + 1} / {candidateIds.length}
                      </span>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="size-7"
                        disabled={!nextId}
                        onClick={() => handleNavigateTo(nextId)}
                        title="Ứng viên tiếp theo"
                      >
                        <ChevronRight className="size-4" />
                      </Button>
                    </div>
                  )}

                  <div className="text-right">
                    <div className={cn('text-2xl font-bold tabular-nums', formatScoreColor(detail.overallScore))}>
                      {detail.overallScore.toFixed(1)}
                      <span className="text-sm font-normal text-muted-foreground"> / 100</span>
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Độ tin cậy: {Math.round(detail.confidenceScore * 100)}%
                    </div>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    className="size-8"
                    onClick={() => setExpanded((v) => !v)}
                    title={expanded ? 'Thu gọn cửa sổ' : 'Phóng rộng toàn màn hình'}
                  >
                    {expanded ? <Minimize2 className="size-4" /> : <Maximize2 className="size-4" />}
                  </Button>
                </div>
              </div>
            ) : (
              <>
                <DialogTitle>Chi tiết đánh giá ứng viên</DialogTitle>
                <DialogDescription className="sr-only">Đang tải thông tin chi tiết đánh giá ứng viên</DialogDescription>
              </>
            )}
          </DialogHeader>

          {/* Body: Side-by-Side Split */}
          {detailQuery.isLoading ? (
            <div className="grid flex-1 gap-4 p-6 lg:grid-cols-2">
              <Skeleton className="h-full" />
              <Skeleton className="h-full" />
            </div>
          ) : detailQuery.isError || !detail ? (
            <div className="flex flex-1 items-center justify-center p-6">
              <ErrorState
                message={getErrorMessage(detailQuery.error, 'Không tải được chi tiết đánh giá.')}
                onRetry={() => void detailQuery.refetch()}
              />
            </div>
          ) : (
            <div className="grid min-h-0 flex-1 grid-rows-2 divide-y overflow-hidden lg:grid-cols-12 lg:grid-rows-1 lg:divide-x lg:divide-y-0">
              {/* LEFT PANE: CV gốc (PDF / Ảnh) & Highlight dẫn chứng */}
              <div className="flex h-full min-h-0 flex-col overflow-hidden lg:col-span-6">
                <CvDocumentPane
                  campaignId={campaignId}
                  detail={detail}
                  open={open}
                  blindMode={blindMode}
                  canCheck={canCheck}
                  canViewOriginal={canPreviewDocument}
                  activeTab={effectiveLeftTab}
                  onTabChange={(nextTab) => {
                    if (canPreviewDocument) {
                      setLeftTab(nextTab)
                    } else {
                      setLeftTab('anonymized')
                    }
                  }}
                  activeQuote={activeQuote}
                  onClearActiveQuote={() => setActiveQuote(null)}
                />
              </div>

              {/* RIGHT PANE: XAI, Duyệt HITL / Sửa điểm, Lịch sử */}
              <div className="flex h-full min-h-0 flex-col overflow-hidden lg:col-span-6">
                <Tabs
                  value={rightTab}
                  onValueChange={(v) => setRightTab(v as 'xai' | 'hitl' | 'history')}
                  className="flex min-h-0 flex-1 flex-col"
                >
                  <div className="shrink-0 border-b px-4 py-2.5">
                    <TabsList className="h-8">
                      <TabsTrigger value="xai" className="text-xs">
                        <Sparkles className="mr-1 size-3.5" /> Giải thích AI (XAI)
                      </TabsTrigger>
                      <TabsTrigger value="hitl" className="text-xs">
                        <ShieldCheck className="mr-1 size-3.5" />
                        {canCheck ? 'Phê duyệt (Final Gate)' : 'Đề xuất sửa điểm'}
                        {detail.hasPendingOverride && (
                          <Badge variant="secondary" className="ml-1.5 h-4 px-1 text-[10px]">
                            1
                          </Badge>
                        )}
                      </TabsTrigger>
                      <TabsTrigger value="history" className="text-xs">
                        <History className="mr-1 size-3.5" /> Lịch sử ({detail.hitlHistory.length})
                      </TabsTrigger>
                    </TabsList>
                  </div>

                  <TabsContent value="xai" className="mt-0 min-h-0 flex-1 overflow-hidden">
                    <ScrollArea className="h-full">
                      <div className="p-5">
                        <XaiAnalysisPane
                          detail={detail}
                          blindMode={blindMode}
                          activeQuote={activeQuote}
                          onSelectQuote={handleSelectQuote}
                        />
                      </div>
                    </ScrollArea>
                  </TabsContent>

                  <TabsContent value="hitl" className="mt-0 min-h-0 flex-1 overflow-hidden">
                    <ScrollArea className="h-full">
                      <div className="space-y-4 p-5">
                        {canCheck ? (
                          <HitlFinalGatePanel
                            campaignId={campaignId}
                            detail={detail}
                            canCheck={true}
                            disabled={disabled}
                            onFinalized={(decision) => {
                              if (!onGoToStage) return
                              if (decision === 'FINAL_SHORTLISTED') {
                                onGoToStage('shortlist')
                              } else if (decision === 'FINAL_REJECTED') {
                                onGoToStage('rejected')
                              } else {
                                onGoToStage('review')
                              }
                            }}
                          />
                        ) : (
                          <>
                            <DraftOverrideForm campaignId={campaignId} detail={detail} disabled={disabled} />
                            <HitlFinalGatePanel
                              campaignId={campaignId}
                              detail={detail}
                              canCheck={false}
                              disabled={disabled}
                            />
                          </>
                        )}
                      </div>
                    </ScrollArea>
                  </TabsContent>

                  <TabsContent value="history" className="mt-0 min-h-0 flex-1 overflow-hidden">
                    <ScrollArea className="h-full">
                      <div className="p-5">
                        <HitlHistoryTimeline items={detail.hitlHistory} />
                      </div>
                    </ScrollArea>
                  </TabsContent>
                </Tabs>

                {/* Footer gọn, tách biệt rõ theo vai trò & tránh trùng nút */}
                <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t bg-muted/20 px-4 py-2.5">
                  <div className="text-xs text-muted-foreground">
                    {isFinalized
                      ? detail.hitlStatus === 'final_shortlisted'
                        ? 'Đã chốt Shortlist · Sẵn sàng mời phỏng vấn'
                        : 'Đã chốt Loại hồ sơ'
                      : canCheck
                        ? 'Vai trò: HR Manager (Checker)'
                        : 'Vai trò: Recruiter (Maker)'}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {!canCheck && canMakerPropose && (
                      <>
                        {rightTab !== 'hitl' && (
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            className="h-8 text-xs"
                            onClick={() => setRightTab('hitl')}
                          >
                            <SlidersHorizontal className="mr-1.5 size-3.5" /> Sửa điểm
                          </Button>
                        )}
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          className="h-8 text-xs"
                          disabled={proposeMutation.isPending}
                          onClick={() => setProposeAction('PROPOSE_REJECT')}
                        >
                          <ThumbsDown className="mr-1.5 size-3.5 text-orange-600" /> Đề xuất Loại
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          className="h-8 text-xs"
                          disabled={proposeMutation.isPending}
                          onClick={() => setProposeAction('PROPOSE_SHORTLIST')}
                        >
                          <Send className="mr-1.5 size-3.5" /> Đề xuất Shortlist
                        </Button>
                      </>
                    )}

                    {canCheck && rightTab !== 'hitl' && (
                      <Button type="button" size="sm" className="h-8 text-xs" onClick={() => setRightTab('hitl')}>
                        <ShieldCheck className="mr-1.5 size-3.5" />
                        {detail.hasPendingOverride
                          ? 'Duyệt sửa điểm & Chốt'
                          : isFinalized
                            ? 'Xem / Thay đổi quyết định'
                            : 'Chốt phê duyệt (Final Gate)'}
                      </Button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <ProposeReviewDialog
        open={proposeAction !== null}
        onOpenChange={(isOpen) => {
          if (!isOpen) setProposeAction(null)
        }}
        action={proposeAction ?? 'PROPOSE_SHORTLIST'}
        targetLabel={detail ? detail.maskedCode : ''}
        isPending={proposeMutation.isPending}
        onSubmitAction={handleSubmitPropose}
      />
    </>
  )
}
