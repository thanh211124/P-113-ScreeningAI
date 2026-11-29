import { useState } from 'react'
import {
  AlertTriangle,
  Award,
  CheckCircle2,
  Cpu,
  Download,
  ExternalLink,
  FileText,
  Quote,
  ShieldAlert,
  ShieldCheck,
  Star,
  UserCheck,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import ErrorState from '@/components/error-state'
import CertificateCheckPanel from '@/features/screenings/components/certificate-check-panel'
import VerdictBadge from '@/features/screenings/components/verdict-badge'
import {
  AgentRagAuditCard,
  analyzeEvidenceQuote,
  buildEvidenceExplanation,
  parseStructuredRationale,
} from '@/features/screenings/components/xai-analysis-pane'
import {
  CERT_CHECK_STATUS_META,
  ENGINE_LABELS,
  STAGE_LABELS,
  formatBarColor,
  formatScoreColor,
} from '@/features/screenings/screening-labels'
import { getErrorMessage } from '@/api/api-error'
import { useOriginalResumeFile, useScreeningDetail, useToggleShortlist } from '@/hooks/use-screenings'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

interface ScreeningDetailDialogProps {
  campaignId: string
  screeningId: string | null
  open: boolean
  onOpenChange: (open: boolean) => void
  disabled?: boolean
}

function ScoreBar({ label, score, weight }: { label: string; score: number; weight?: number }) {
  const pct = Math.max(0, Math.min(100, score))
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-foreground">
          {label}
          {weight !== undefined && (
            <span className="ml-1 font-normal text-muted-foreground">({Math.round(weight * 100)}%)</span>
          )}
        </span>
        <span className={cn('font-semibold tabular-nums', formatScoreColor(pct))}>{pct.toFixed(1)}</span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
        <div className={cn('h-full transition-all', formatBarColor(pct))} style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

export default function ScreeningDetailDialog({
  campaignId,
  screeningId,
  open,
  onOpenChange,
  disabled = false,
}: ScreeningDetailDialogProps) {
  const [rightTab, setRightTab] = useState<'original' | 'anonymized'>('original')
  const [notesDraft, setNotesDraft] = useState<Record<string, string>>({})
  const [selectedFileKeyByScreening, setSelectedFileKeyByScreening] = useState<Record<string, string | null>>({})

  const detailQuery = useScreeningDetail(campaignId, open ? screeningId : null)
  const detail = detailQuery.data
  const activeS3Key = detail ? (selectedFileKeyByScreening[detail.id] ?? null) : null

  const originalFileQuery = useOriginalResumeFile(
    campaignId,
    open ? screeningId : null,
    open && rightTab === 'original' && Boolean(detail?.s3Key),
    activeS3Key,
  )
  const toggleMutation = useToggleShortlist(campaignId)

  const notes = detail ? (notesDraft[detail.id] ?? detail.reviewerNotes ?? '') : ''

  function handleSelectFileKey(key: string | null) {
    if (!detail) return
    setSelectedFileKeyByScreening((prev) => ({ ...prev, [detail.id]: key }))
  }

  function handleNotesChange(value: string) {
    if (!detail) return
    setNotesDraft((prev) => ({ ...prev, [detail.id]: value }))
  }

  function handleReviewAction(nextShortlisted: boolean) {
    if (!detail) return
    toggleMutation.mutate(
      {
        screeningId: detail.id,
        input: {
          isShortlisted: nextShortlisted,
          reviewerNotes: notes.trim() || undefined,
        },
      },
      {
        onSuccess: (updated) => {
          toast.success(
            updated.isShortlisted
              ? `Đã đưa ${updated.maskedCode} vào Shortlist`
              : `Đã gỡ ${updated.maskedCode} khỏi Shortlist`,
          )
        },
        onError: (err) => toast.error(getErrorMessage(err, 'Không thể cập nhật trạng thái duyệt.')),
      },
    )
  }

  const isPdf = (originalFileQuery.data?.mimeType ?? '').toLowerCase().includes('pdf') ||
    (detail?.originalFilename ?? '').toLowerCase().endsWith('.pdf')

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex h-[90vh] max-w-[96vw] flex-col gap-0 overflow-hidden p-0 sm:max-w-6xl">
        {/* Header */}
        <DialogHeader className="shrink-0 border-b px-6 py-4">
          {detail ? (
            <div className="flex flex-wrap items-center justify-between gap-3 pr-6">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  {detail.rankPosition != null && (
                    <Badge variant="secondary" className="font-mono">
                      #{detail.rankPosition}
                    </Badge>
                  )}
                  <DialogTitle className="font-mono text-lg">{detail.maskedCode}</DialogTitle>
                  <VerdictBadge verdict={detail.verdict} compact />
                  {detail.isShortlisted && (
                    <Badge className="bg-emerald-600 text-white hover:bg-emerald-600">
                      <Star className="mr-1 size-3 fill-current" /> Shortlisted
                    </Badge>
                  )}
                </div>
                <DialogDescription className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="truncate">{detail.originalFilename}</span>
                  <span>·</span>
                  <span>{STAGE_LABELS[detail.stage]}</span>
                  <span>·</span>
                  <span className="inline-flex items-center gap-1">
                    <Cpu className="size-3" />
                    {ENGINE_LABELS[detail.scoreBreakdown.evaluationEngine] ?? detail.scoreBreakdown.evaluationEngine}
                  </span>
                </DialogDescription>
              </div>
              <div className="text-right">
                <div className={cn('text-2xl font-bold tabular-nums', formatScoreColor(detail.overallScore))}>
                  {detail.overallScore.toFixed(1)}
                  <span className="text-sm font-normal text-muted-foreground"> / 100</span>
                </div>
                <div className="text-[11px] text-muted-foreground">
                  Độ tin cậy: {Math.round(detail.confidenceScore * 100)}%
                </div>
              </div>
            </div>
          ) : (
            <DialogTitle>Chi tiết đánh giá ứng viên</DialogTitle>
          )}
        </DialogHeader>

        {/* Body */}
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
          <div className="grid min-h-0 flex-1 grid-rows-2 divide-y lg:grid-cols-12 lg:grid-rows-1 lg:divide-x lg:divide-y-0">
            {/* LEFT PANE: AI Evaluation, 4-Pillar Scores, Evidence & Flags */}
            <ScrollArea className="h-full min-h-0 lg:col-span-6">
              <div className="space-y-5 p-6">
                {/* Stage 1 Hard Knockout Gate */}
                {detail.knockoutPassed ? (
                  <Alert className="border-emerald-200 bg-emerald-50/60 dark:border-emerald-900 dark:bg-emerald-950/30">
                    <ShieldCheck className="size-4 text-emerald-600" />
                    <AlertTitle className="text-sm text-emerald-800 dark:text-emerald-300">
                      Vòng 1 (Hard Knockout Gates): Đạt
                    </AlertTitle>
                    <AlertDescription className="text-xs text-emerald-700 dark:text-emerald-400">
                      Ứng viên đáp ứng các điều kiện lọc cứng (kinh nghiệm, ngân sách, kỹ năng cốt lõi, timeline) và đã
                      được chuyển sang Vòng 2 đánh giá ngữ nghĩa.
                    </AlertDescription>
                  </Alert>
                ) : (
                  <Alert variant="destructive">
                    <ShieldAlert className="size-4" />
                    <AlertTitle className="text-sm">Vòng 1 (Hard Knockout Gates): Không đạt (Loại cứng)</AlertTitle>
                    <AlertDescription className="mt-1 space-y-1 text-xs">
                      <ul className="list-disc space-y-1 pl-4">
                        {detail.knockoutReasons.map((reason, idx) => (
                          <li key={idx}>{reason}</li>
                        ))}
                      </ul>
                    </AlertDescription>
                  </Alert>
                )}

                {/* Timeline & Anomaly Warning Flags */}
                {(detail.flags.anomalies.length > 0 ||
                  detail.flags.dateOverlapDetected ||
                  detail.flags.employmentGapDetected ||
                  detail.flags.salaryExpectationExceeded) && (
                  <Alert className="border-amber-200 bg-amber-50/70 dark:border-amber-900 dark:bg-amber-950/30">
                    <AlertTriangle className="size-4 text-amber-600" />
                    <AlertTitle className="text-sm text-amber-800 dark:text-amber-300">
                      Cảnh báo bất thường (Timeline & Ngân sách)
                    </AlertTitle>
                    <AlertDescription className="mt-1 space-y-1 text-xs text-amber-800 dark:text-amber-300">
                      <ul className="list-disc space-y-1 pl-4">
                        {detail.flags.anomalies.map((item, idx) => (
                          <li key={idx}>{item}</li>
                        ))}
                        {detail.flags.salaryExpectationExceeded && (
                          <li>Mức lương kỳ vọng vượt trần ngân sách tối đa của JD.</li>
                        )}
                      </ul>
                    </AlertDescription>
                  </Alert>
                )}

                {/* 4-Pillar Score Breakdown */}
                <div className="space-y-3 rounded-lg border p-4">
                  <div className="flex items-center justify-between">
                    <h3 className="flex items-center gap-1.5 text-sm font-semibold">
                      <Award className="size-4 text-primary" /> Bảng điểm 4 trụ cột
                    </h3>
                    <span className="text-[11px] text-muted-foreground">
                      Code: {detail.deterministicScore.toFixed(1)} · AI Semantic: {detail.semanticScore.toFixed(1)}
                    </span>
                  </div>
                  <div className="space-y-3">
                    <ScoreBar
                      label="Kỹ năng chuyên môn (Skills)"
                      score={detail.skillScore}
                      weight={detail.scoreBreakdown.weightsUsed.skill_weight}
                    />
                    <ScoreBar
                      label="Kinh nghiệm làm việc (Experience)"
                      score={detail.experienceScore}
                      weight={detail.scoreBreakdown.weightsUsed.experience_weight}
                    />
                    <ScoreBar
                      label="Học vấn & Chứng chỉ (Education)"
                      score={detail.educationScore}
                      weight={detail.scoreBreakdown.weightsUsed.education_weight}
                    />
                    <ScoreBar
                      label="Độ phù hợp lĩnh vực (Domain)"
                      score={detail.domainScore}
                      weight={detail.scoreBreakdown.weightsUsed.domain_weight}
                    />
                  </div>
                  <Separator />
                  <div className="grid grid-cols-2 gap-2 text-xs text-muted-foreground">
                    <div>
                      Kinh nghiệm tính toán:{' '}
                      <strong className="text-foreground">{detail.parsedCv.totalExperienceYears} năm</strong>
                    </div>
                    <div>
                      Học vấn:{' '}
                      <strong className="text-foreground">{detail.parsedCv.highestEducation || 'Chưa rõ'}</strong>
                    </div>
                  </div>
                </div>

                {/* Skills Alignment */}
                <div className="space-y-3 rounded-lg border p-4">
                  <h3 className="text-sm font-semibold">Đối soát kỹ năng với JD</h3>
                  <div className="space-y-2.5 text-xs">
                    <div>
                      <div className="mb-1 text-muted-foreground">Kỹ năng bắt buộc đạt được</div>
                      <div className="flex flex-wrap gap-1.5">
                        {detail.scoreBreakdown.matchedMandatorySkills.length > 0 ? (
                          detail.scoreBreakdown.matchedMandatorySkills.map((s) => (
                            <Badge
                              key={s}
                              variant="outline"
                              className="border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300"
                            >
                              <CheckCircle2 className="mr-1 size-3" /> {s}
                            </Badge>
                          ))
                        ) : (
                          <span className="text-muted-foreground">Không có</span>
                        )}
                      </div>
                    </div>

                    {detail.scoreBreakdown.missingMandatorySkills.length > 0 && (
                      <div>
                        <div className="mb-1 text-muted-foreground">Kỹ năng bắt buộc còn thiếu</div>
                        <div className="flex flex-wrap gap-1.5">
                          {detail.scoreBreakdown.missingMandatorySkills.map((s) => (
                            <Badge
                              key={s}
                              variant="outline"
                              className="border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-300"
                            >
                              <XCircle className="mr-1 size-3" /> {s}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    )}

                    {detail.scoreBreakdown.matchedPreferredSkills.length > 0 && (
                      <div>
                        <div className="mb-1 text-muted-foreground">Kỹ năng ưu tiên / điểm cộng</div>
                        <div className="flex flex-wrap gap-1.5">
                          {detail.scoreBreakdown.matchedPreferredSkills.map((s) => (
                            <Badge key={s} variant="secondary">
                              {s}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                {/* AI Rationale — Structured */}
                {(() => {
                  const structured = parseStructuredRationale(detail.aiRationale || '', detail)
                  return (
                    <div className="space-y-3 rounded-lg border p-4">
                      <h3 className="text-sm font-semibold">Lý giải đánh giá (AI Rationale)</h3>
                      {structured.summary ? (
                        <div className="space-y-2.5 text-xs leading-relaxed">
                          <div className="rounded-md border border-border/80 bg-muted/30 p-3">
                            <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                              Nhận định tổng quan
                            </div>
                            <p className="text-foreground">{structured.summary}</p>
                          </div>
                          {structured.strengths.length > 0 && (
                            <div className="rounded-md border border-emerald-200/80 bg-emerald-50/40 p-3 dark:border-emerald-900/60 dark:bg-emerald-950/20">
                              <div className="mb-1 font-semibold text-emerald-800 dark:text-emerald-300">
                                Điểm mạnh &amp; Tiêu chí đáp ứng
                              </div>
                              <ul className="list-disc space-y-1 pl-4 text-emerald-950/90 dark:text-emerald-100/90">
                                {structured.strengths.map((item, idx) => (
                                  <li key={idx}>{item}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                          {structured.concerns.length > 0 && (
                            <div className="rounded-md border border-amber-200/80 bg-amber-50/40 p-3 dark:border-amber-900/60 dark:bg-amber-950/20">
                              <div className="mb-1 font-semibold text-amber-800 dark:text-amber-300">
                                Điểm cần lưu ý &amp; Khoảng trống
                              </div>
                              <ul className="list-disc space-y-1 pl-4 text-amber-950/90 dark:text-amber-100/90">
                                {structured.concerns.map((item, idx) => (
                                  <li key={idx}>{item}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                          {structured.recommendation && (
                            <div className="rounded-md border border-sky-200/80 bg-sky-50/40 p-3 dark:border-sky-900/60 dark:bg-sky-950/20">
                              <div className="mb-1 font-semibold text-sky-800 dark:text-sky-300">
                                Khuyến nghị thẩm định
                              </div>
                              <p className="text-sky-950/90 dark:text-sky-100/90">{structured.recommendation}</p>
                            </div>
                          )}
                        </div>
                      ) : (
                        <p className="text-xs text-muted-foreground">Chưa có lý giải.</p>
                      )}
                    </div>
                  )
                })()}

                {/* Verbatim Evidence Quotes — Specific Pillar & Exact CV Location */}
                {detail.scoreBreakdown.evidenceQuotes.length > 0 && (
                  <div className="space-y-2.5 rounded-lg border p-4">
                    <h3 className="flex items-center gap-1.5 text-sm font-semibold">
                      <Quote className="size-4 text-primary" /> Dẫn chứng nguyên văn từ CV
                    </h3>
                    <div className="space-y-2.5">
                      {detail.scoreBreakdown.evidenceQuotes.map((quote, idx) => {
                        const meta = analyzeEvidenceQuote(quote, detail, true)
                        return (
                          <div key={idx} className="space-y-1.5 rounded-lg border border-border/80 bg-muted/20 p-3">
                            <div className="flex flex-wrap items-center gap-1.5">
                              {meta.pillars.map((pillar) => (
                                <Badge
                                  key={pillar.id}
                                  variant="outline"
                                  className={cn('h-5 px-2 text-[10px] font-medium', pillar.badgeClass)}
                                >
                                  Chứng minh: {pillar.label}
                                </Badge>
                              ))}
                              <Badge variant="secondary" className="h-5 px-2 text-[10px] font-normal">
                                {meta.location.section}
                                {meta.location.lineNumber !== null ? ` · Dòng ${meta.location.lineNumber}` : ''}
                              </Badge>
                            </div>
                            <blockquote className="border-l-2 border-primary/50 bg-background/80 py-1.5 pl-3 pr-2 text-xs text-foreground">
                              &ldquo;{quote}&rdquo;
                            </blockquote>
                            <p className="text-[11px] text-muted-foreground">{buildEvidenceExplanation(meta)}</p>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                )}

                {/* RAG Standard JD References & LangGraph Agent Trace */}
                <AgentRagAuditCard scoreBreakdown={detail.scoreBreakdown} />

                {/* Candidate PII (Unlocked when shortlisted) */}
                {detail.candidatePii && (
                  <div className="space-y-2 rounded-lg border border-emerald-200 bg-emerald-50/40 p-4 dark:border-emerald-900 dark:bg-emerald-950/20">
                    <h3 className="flex items-center gap-1.5 text-sm font-semibold text-emerald-800 dark:text-emerald-300">
                      <UserCheck className="size-4" /> Thông tin liên hệ (Đã mở khoá sau Shortlist)
                    </h3>
                    <dl className="grid grid-cols-1 gap-1.5 text-xs sm:grid-cols-2">
                      <div>
                        <dt className="text-muted-foreground">Họ tên</dt>
                        <dd className="font-medium">{detail.candidatePii.fullName}</dd>
                      </div>
                      <div>
                        <dt className="text-muted-foreground">Email</dt>
                        <dd className="font-medium">{detail.candidatePii.email}</dd>
                      </div>
                      {detail.candidatePii.phone && (
                        <div>
                          <dt className="text-muted-foreground">Điện thoại</dt>
                          <dd className="font-medium">{detail.candidatePii.phone}</dd>
                        </div>
                      )}
                      {detail.candidatePii.address && (
                        <div>
                          <dt className="text-muted-foreground">Địa chỉ</dt>
                          <dd className="font-medium">{detail.candidatePii.address}</dd>
                        </div>
                      )}
                    </dl>
                  </div>
                )}
              </div>
            </ScrollArea>

            {/* RIGHT PANE: Original CV Viewer (Pre-signed URL) + HITL Review Bar */}
            <div className="flex min-h-0 flex-col lg:col-span-6">
              <Tabs
                value={rightTab}
                onValueChange={(v) => setRightTab(v as 'original' | 'anonymized')}
                className="flex min-h-0 flex-1 flex-col"
              >
                <div className="flex items-center justify-between border-b px-4 py-2.5">
                  <TabsList className="h-8">
                    <TabsTrigger value="original" className="text-xs">
                      <FileText className="mr-1 size-3.5" /> CV gốc (MinIO/S3)
                    </TabsTrigger>
                    <TabsTrigger value="anonymized" className="text-xs">
                      Văn bản ẩn danh
                    </TabsTrigger>
                  </TabsList>

                  {originalFileQuery.data?.downloadUrl && (
                    <Button variant="outline" size="sm" className="h-8 text-xs" asChild>
                      <a href={originalFileQuery.data.downloadUrl} target="_blank" rel="noopener noreferrer">
                        <ExternalLink className="mr-1 size-3.5" /> Mở tab mới
                      </a>
                    </Button>
                  )}
                </div>

                <TabsContent value="original" className="mt-0 flex min-h-0 flex-1 flex-col gap-3 p-4">
                  <CertificateCheckPanel campaignId={campaignId} detail={detail} />
                  {detail.attachments.length > 0 && (
                    <div className="flex shrink-0 flex-wrap items-center gap-1.5 rounded-md border bg-muted/30 p-2">
                      <Button
                        type="button"
                        size="sm"
                        variant={activeS3Key === null ? 'default' : 'outline'}
                        className="h-7 px-2.5 text-xs"
                        onClick={() => handleSelectFileKey(null)}
                      >
                        <FileText className="mr-1 size-3" /> CV chính
                      </Button>
                      {detail.attachments.map((att) => (
                        <Button
                          key={att.s3Key}
                          type="button"
                          size="sm"
                          variant={activeS3Key === att.s3Key ? 'default' : 'outline'}
                          className="h-7 max-w-[220px] px-2.5 text-xs"
                          onClick={() => handleSelectFileKey(att.s3Key)}
                          title={`${att.fileName} (Ghép: ${att.matchMethod} · ${Math.round(att.matchConfidence * 100)}%)${
                            att.verification ? ` · ${CERT_CHECK_STATUS_META[att.verification.status].label}` : ''
                          }`}
                        >
                          <Award
                            className={cn(
                              'mr-1 size-3 shrink-0',
                              att.verification?.status === 'name_mismatch' && 'text-rose-600',
                              att.verification?.status === 'verified' && !att.verification.isExpired && 'text-emerald-600',
                            )}
                          />
                          <span className="truncate">{att.fileName}</span>
                        </Button>
                      ))}
                    </div>
                  )}

                  <div className="min-h-0 flex-1">
                    {originalFileQuery.isLoading ? (
                      <div className="flex h-full flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
                        <Spinner className="size-6" />
                        <span>Đang lấy Pre-signed URL từ Object Storage...</span>
                      </div>
                    ) : originalFileQuery.isError ? (
                      <div className="flex h-full flex-col items-center justify-center gap-3 rounded-lg border border-dashed p-6 text-center">
                        <AlertTriangle className="size-8 text-amber-500" />
                        <div className="space-y-1">
                          <p className="text-sm font-medium">Không tải được file gốc từ Object Storage</p>
                          <p className="text-xs text-muted-foreground">
                            {getErrorMessage(originalFileQuery.error, 'Kiểm tra kết nối Object Storage hoặc xem tab Văn bản ẩn danh.')}
                          </p>
                        </div>
                        <Button variant="outline" size="sm" onClick={() => setRightTab('anonymized')}>
                          Xem văn bản ẩn danh
                        </Button>
                      </div>
                    ) : originalFileQuery.data ? (
                      isPdf ? (
                        <iframe
                          title={originalFileQuery.data.fileName}
                          src={originalFileQuery.data.downloadUrl}
                          className="h-full w-full rounded-md border bg-white"
                        />
                      ) : (
                        <div className="flex h-full flex-col items-center justify-center gap-4 rounded-lg border border-dashed p-6 text-center">
                          <FileText className="size-10 text-primary" />
                          <div className="space-y-1">
                            <p className="text-sm font-medium">{originalFileQuery.data.fileName}</p>
                            <p className="text-xs text-muted-foreground">
                              Trình duyệt không hỗ trợ xem trực tiếp định dạng {originalFileQuery.data.mimeType}. Bạn có
                              thể tải file gốc xuống hoặc xem nội dung ở tab Văn bản ẩn danh.
                            </p>
                          </div>
                          <div className="flex gap-2">
                            <Button size="sm" asChild>
                              <a href={originalFileQuery.data.downloadUrl} target="_blank" rel="noopener noreferrer">
                                <Download className="mr-1.5 size-4" /> Tải file gốc
                              </a>
                            </Button>
                            <Button variant="outline" size="sm" onClick={() => setRightTab('anonymized')}>
                              Xem văn bản ẩn danh
                            </Button>
                          </div>
                        </div>
                      )
                    ) : (
                      <div className="flex h-full items-center justify-center text-xs text-muted-foreground">
                        Không có đường dẫn file gốc.
                      </div>
                    )}
                  </div>
                </TabsContent>

                <TabsContent value="anonymized" className="mt-0 min-h-0 flex-1 overflow-hidden p-4">
                  <ScrollArea className="h-full rounded-md border bg-muted/20 p-4">
                    <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-foreground">
                      {detail.anonymizedText || 'Không có dữ liệu văn bản.'}
                    </pre>
                  </ScrollArea>
                </TabsContent>
              </Tabs>

              {/* Sticky HITL Recruiter Review Bar */}
              <div className="shrink-0 space-y-3 border-t bg-muted/20 p-4">
                <div className="flex items-center justify-between">
                  <Label htmlFor="reviewer-notes" className="text-xs font-semibold">
                    Đánh giá thủ công (Human-in-the-Loop)
                  </Label>
                  {detail.reviewedAt && (
                    <span className="text-[11px] text-muted-foreground">
                      Duyệt lần cuối: {formatDateTime(detail.reviewedAt)}
                    </span>
                  )}
                </div>
                <Textarea
                  id="reviewer-notes"
                  rows={2}
                  placeholder="Ghi chú của Recruiter về ứng viên (VD: Phù hợp văn hoá đội ngũ, mời phỏng vấn vòng 1)..."
                  value={notes}
                  onChange={(e) => handleNotesChange(e.target.value)}
                  disabled={disabled || toggleMutation.isPending}
                  className="bg-background text-xs"
                />
                <div className="flex flex-wrap items-center justify-end gap-2">
                  {detail.isShortlisted ? (
                    <>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={disabled || toggleMutation.isPending}
                        onClick={() => handleReviewAction(false)}
                      >
                        Gỡ khỏi Shortlist
                      </Button>
                      <Button
                        size="sm"
                        disabled={disabled || toggleMutation.isPending}
                        onClick={() => handleReviewAction(true)}
                      >
                        {toggleMutation.isPending && <Spinner className="size-3.5" />}
                        Lưu ghi chú
                      </Button>
                    </>
                  ) : (
                    <Button
                      size="sm"
                      className="bg-emerald-600 text-white hover:bg-emerald-700"
                      disabled={disabled || toggleMutation.isPending}
                      onClick={() => handleReviewAction(true)}
                    >
                      {toggleMutation.isPending && <Spinner className="size-3.5" />}
                      <Star className="mr-1.5 size-3.5" /> Đưa vào Shortlist
                    </Button>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
