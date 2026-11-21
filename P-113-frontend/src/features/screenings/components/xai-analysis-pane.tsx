import {
  AlertTriangle,
  Award,
  Calendar,
  CheckCircle2,
  Copy,
  Lock,
  Quote,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCheck,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import { formatBarColor, formatScoreColor } from '@/features/screenings/screening-labels'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { ScreeningDetail } from '@/types/api'

interface XaiAnalysisPaneProps {
  detail: ScreeningDetail
  blindMode?: boolean
  activeQuote: string | null
  onSelectQuote: (quote: string) => void
}

function ScoreBar({
  label,
  score,
  weight,
  originalAiScore,
}: {
  label: string
  score: number
  weight?: number
  originalAiScore?: number
}) {
  const pct = Math.max(0, Math.min(100, score))
  const hasChanged = originalAiScore !== undefined && Math.abs(originalAiScore - score) >= 0.05
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-foreground">
          {label}
          {weight !== undefined && (
            <span className="ml-1 font-normal text-muted-foreground">({Math.round(weight * 100)}%)</span>
          )}
        </span>
        <div className="flex items-center gap-1.5">
          {hasChanged && (
            <span className="font-mono text-[11px] text-muted-foreground line-through">
              {originalAiScore.toFixed(1)}
            </span>
          )}
          <span className={cn('font-semibold tabular-nums', formatScoreColor(pct))}>{pct.toFixed(1)}</span>
        </div>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
        <div className={cn('h-full transition-all', formatBarColor(pct))} style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

export default function XaiAnalysisPane({
  detail,
  blindMode = true,
  activeQuote,
  onSelectQuote,
}: XaiAnalysisPaneProps) {
  const origScores = detail.scoreBreakdown.originalAiScores
  const w = detail.scoreBreakdown.weightsUsed
  const wSkill = Math.round((w.skill_weight ?? 0.4) * 100)
  const wExp = Math.round((w.experience_weight ?? 0.3) * 100)
  const wEdu = Math.round((w.education_weight ?? 0.15) * 100)
  const wDom = Math.round((w.domain_weight ?? 0.15) * 100)

  function handleCopyQuote(quote: string) {
    void navigator.clipboard.writeText(quote).then(() => {
      toast.success('Đã sao chép câu trích dẫn.')
    })
  }

  const normalizedAnonText = (detail.anonymizedText || '').trim().replace(/\s+/g, ' ').toLowerCase()
  const unverifiedSet = new Set(detail.scoreBreakdown.unverifiedEvidenceQuotes ?? [])

  function isQuoteGrounded(quote: string): boolean {
    if (unverifiedSet.has(quote)) return false
    const nq = quote.trim().replace(/\s+/g, ' ').toLowerCase()
    return nq.length >= 4 && normalizedAnonText.includes(nq)
  }

  return (
    <div className="space-y-5">
      {/* Pass vòng CV — Tóm tắt chuẩn bị câu hỏi phỏng vấn chuyên sâu */}
      {detail.hitlStatus === 'final_shortlisted' && (
        <div className="space-y-2.5 rounded-lg border border-emerald-300 bg-emerald-50/60 p-4 dark:border-emerald-900 dark:bg-emerald-950/25">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-1.5 text-sm font-semibold text-emerald-900 dark:text-emerald-200">
              <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
              Đã Pass vòng CV — Trọng tâm chuẩn bị câu hỏi phỏng vấn
            </h3>
            <Badge
              variant="outline"
              className="border-emerald-300 bg-background text-[11px] font-medium text-emerald-700 dark:border-emerald-800 dark:text-emerald-300"
            >
              Sẵn sàng vòng phỏng vấn
            </Badge>
          </div>
          <div className="grid gap-2 text-xs sm:grid-cols-2">
            <div className="rounded-md border border-emerald-200/80 bg-background/80 p-2.5 dark:border-emerald-900/60">
              <div className="font-medium text-emerald-800 dark:text-emerald-300">
                Điểm mạnh cần đào sâu thực chiến
              </div>
              <p className="mt-1 text-muted-foreground">
                {detail.scoreBreakdown.matchedMandatorySkills.length > 0
                  ? detail.scoreBreakdown.matchedMandatorySkills.slice(0, 6).join(', ')
                  : 'Hỏi sâu kinh nghiệm dự án và kiến trúc đã triển khai trên CV.'}
              </p>
            </div>
            <div className="rounded-md border border-amber-200/80 bg-background/80 p-2.5 dark:border-amber-900/60">
              <div className="font-medium text-amber-800 dark:text-amber-300">
                Lỗ hổng & Điểm cần kiểm chứng
              </div>
              <p className="mt-1 text-muted-foreground">
                {detail.scoreBreakdown.missingMandatorySkills.length > 0
                  ? `Thiếu kỹ năng JD: ${detail.scoreBreakdown.missingMandatorySkills.join(', ')}`
                  : detail.flags.anomalies.length > 0
                    ? detail.flags.anomalies[0]
                    : 'Đủ kỹ năng bắt buộc — kiểm chứng vai trò đóng góp cá nhân và mức độ senior.'}
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Returned Feedback Banner from HR Manager */}
      {detail.hitlStatus === 'returned_to_pending' && detail.finalDecision && (
        <Alert className="border-amber-300 bg-amber-50/80 dark:border-amber-900 dark:bg-amber-950/40">
          <RotateCcw className="size-4 text-amber-700 dark:text-amber-400" />
          <AlertTitle className="text-sm text-amber-900 dark:text-amber-300">
            Hồ sơ bị HR Manager trả lại sơ duyệt ({detail.finalDecision.decidedByName ?? 'HR Manager'})
          </AlertTitle>
          <AlertDescription className="mt-1 text-xs text-amber-900 dark:text-amber-200">
            <p>{detail.finalDecision.reason || 'Vui lòng kiểm chứng lại hồ sơ và gửi sơ duyệt lại.'}</p>
            {detail.finalDecision.decidedAt && (
              <p className="mt-1 text-[11px] opacity-80">Thời gian: {formatDateTime(detail.finalDecision.decidedAt)}</p>
            )}
          </AlertDescription>
        </Alert>
      )}

      {/* Stage 1 Hard Knockout Gate */}
      {detail.knockoutPassed ? (
        <Alert className="border-emerald-200 bg-emerald-50/60 dark:border-emerald-900 dark:bg-emerald-950/30">
          <ShieldCheck className="size-4 text-emerald-600" />
          <AlertTitle className="text-sm text-emerald-800 dark:text-emerald-300">
            Vòng 1 (Hard Knockout Gates): Đạt
          </AlertTitle>
          <AlertDescription className="text-xs text-emerald-700 dark:text-emerald-400">
            Ứng viên đáp ứng các điều kiện lọc cứng (kinh nghiệm, ngân sách, kỹ năng cốt lõi, timeline) và đã qua Vòng 2
            đánh giá ngữ nghĩa.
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
            Cờ cảnh báo bất thường (Timeline & Ngân sách)
          </AlertTitle>
          <AlertDescription className="mt-1 space-y-1 text-xs text-amber-800 dark:text-amber-300">
            <ul className="list-disc space-y-1 pl-4">
              {detail.flags.anomalies.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
              {detail.flags.dateOverlapDetected && detail.flags.anomalies.length === 0 && (
                <li>Phát hiện chồng lấn thời gian công tác ({detail.flags.dateOverlapMonths} tháng).</li>
              )}
              {detail.flags.employmentGapDetected && detail.flags.anomalies.length === 0 && (
                <li>Phát hiện khoảng trống việc làm kéo dài ({detail.flags.maxEmploymentGapYears} năm).</li>
              )}
              {detail.flags.salaryExpectationExceeded && (
                <li>Mức lương kỳ vọng vượt trần ngân sách tối đa của JD.</li>
              )}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      {/* 3 Core Pillars + Domain Score Breakdown */}
      <div className="space-y-3 rounded-lg border p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <Award className="size-4 text-primary" /> Bảng điểm 3 trụ cột chính & Lĩnh vực
          </h3>
          <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
            {detail.isScoreOverridden && (
              <Badge
                variant="outline"
                className="border-violet-200 bg-violet-50 text-[10px] text-violet-700 dark:border-violet-900 dark:bg-violet-950/50 dark:text-violet-300"
              >
                <Sparkles className="mr-1 size-3" /> Đã hiệu chỉnh (HR duyệt)
              </Badge>
            )}
            <span>
              Code: {detail.deterministicScore.toFixed(1)} · Semantic: {detail.semanticScore.toFixed(1)}
            </span>
          </div>
        </div>

        <div className="space-y-3">
          <ScoreBar
            label="Trụ cột 1 · Kỹ năng chuyên môn (Skills)"
            score={detail.skillScore}
            weight={w.skill_weight}
            originalAiScore={origScores?.skillScore}
          />
          <ScoreBar
            label="Trụ cột 2 · Kinh nghiệm làm việc (Experience)"
            score={detail.experienceScore}
            weight={w.experience_weight}
            originalAiScore={origScores?.experienceScore}
          />
          <ScoreBar
            label="Trụ cột 3 · Học vấn & Chứng chỉ (Education)"
            score={detail.educationScore}
            weight={w.education_weight}
            originalAiScore={origScores?.educationScore}
          />
          <ScoreBar
            label="Độ phù hợp lĩnh vực (Domain)"
            score={detail.domainScore}
            weight={w.domain_weight}
            originalAiScore={origScores?.domainScore}
          />
        </div>

        {/* Công thức minh bạch tính bằng Python (No LLM Arithmetic) */}
        <div className="rounded-md bg-muted/40 px-2.5 py-1.5 font-mono text-[11px] text-muted-foreground">
          Tổng = {wSkill}%×{detail.skillScore.toFixed(1)} + {wExp}%×{detail.experienceScore.toFixed(1)} + {wEdu}%×
          {detail.educationScore.toFixed(1)} + {wDom}%×{detail.domainScore.toFixed(1)} ={' '}
          <strong className="text-foreground">{detail.overallScore.toFixed(1)}</strong>
        </div>

        <Separator />
        <div className="grid grid-cols-2 gap-2 text-xs text-muted-foreground">
          <div>
            Kinh nghiệm tính toán: <strong className="text-foreground">{detail.parsedCv.totalExperienceYears} năm</strong>
          </div>
          <div>
            Học vấn: <strong className="text-foreground">{detail.parsedCv.highestEducation || 'Chưa rõ'}</strong>
          </div>
        </div>

        {detail.parsedCv.workTimeline.length > 0 && (
          <div className="space-y-1.5 pt-1">
            <div className="flex items-center gap-1 text-[11px] font-medium text-muted-foreground">
              <Calendar className="size-3" /> Mốc công tác trích xuất (Deterministic)
            </div>
            <div className="flex flex-wrap gap-1.5">
              {detail.parsedCv.workTimeline.map((item, idx) => (
                <Badge key={idx} variant="secondary" className="font-mono text-[10px]">
                  {item.rawLabel ||
                    `${String(item.startMonth).padStart(2, '0')}/${item.startYear} - ${
                      item.isCurrent ? 'Hiện tại' : `${String(item.endMonth).padStart(2, '0')}/${item.endYear}`
                    }`}
                </Badge>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Verbatim Evidence Quotes — Click to highlight & jump in Left Pane */}
      <div className="space-y-2.5 rounded-lg border p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <Quote className="size-4 text-primary" /> Bằng chứng trích dẫn từ CV (Evidence Grounding)
          </h3>
          {detail.scoreBreakdown.evidenceQuotes.length > 0 && (
            <span className="text-[11px] text-muted-foreground">Bấm trích dẫn để highlight bên trái</span>
          )}
        </div>

        {detail.scoreBreakdown.evidenceQuotes.length > 0 ? (
          <div className="space-y-2">
            {detail.scoreBreakdown.evidenceQuotes.map((quote, idx) => {
              const isSelected = activeQuote === quote
              const grounded = isQuoteGrounded(quote)
              return (
                <div
                  key={idx}
                  className={cn(
                    'flex items-start gap-2 rounded-md border-l-2 py-2 pl-3 pr-2 transition-colors',
                    isSelected
                      ? 'border-primary bg-primary/10 ring-1 ring-primary/40'
                      : grounded
                        ? 'border-amber-500/70 bg-amber-50/50 hover:bg-amber-100/60 dark:bg-amber-950/20 dark:hover:bg-amber-950/40'
                        : 'border-rose-400/80 bg-rose-50/40 hover:bg-rose-100/50 dark:bg-rose-950/20',
                  )}
                >
                  <div className="flex-1 space-y-1">
                    <button
                      type="button"
                      onClick={() => onSelectQuote(quote)}
                      className={cn(
                        'w-full text-left text-xs italic text-foreground',
                        isSelected && 'font-medium',
                      )}
                    >
                      "{quote}"
                    </button>
                    <div className="flex items-center gap-1.5">
                      {grounded ? (
                        <Badge
                          variant="outline"
                          className="h-4 border-emerald-200 bg-emerald-50/80 px-1.5 text-[10px] font-normal text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300"
                        >
                          <CheckCircle2 className="mr-1 size-2.5" /> Khớp nguyên văn CV
                        </Badge>
                      ) : (
                        <Badge
                          variant="outline"
                          className="h-4 border-amber-300 bg-amber-50 px-1.5 text-[10px] font-normal text-amber-800 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-300"
                        >
                          <AlertTriangle className="mr-1 size-2.5" /> Tóm lược AI · Cần đối chiếu CV
                        </Badge>
                      )}
                    </div>
                  </div>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="size-6 shrink-0 text-muted-foreground hover:text-foreground"
                    onClick={() => handleCopyQuote(quote)}
                    title="Sao chép trích dẫn"
                  >
                    <Copy className="size-3" />
                  </Button>
                </div>
              )
            })}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">Chưa có câu trích dẫn nguyên văn từ CV.</p>
        )}
      </div>

      {/* AI Rationale */}
      <div className="space-y-2 rounded-lg border p-4">
        <h3 className="text-sm font-semibold">Giải thích của AI (AI Rationale)</h3>
        <p className="whitespace-pre-line text-sm leading-relaxed text-muted-foreground">
          {detail.aiRationale || 'Chưa có lý giải.'}
        </p>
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

      {/* Candidate PII (Unlocked ONLY when FINAL_SHORTLISTED and Ẩn danh is turned off) */}
      {detail.hitlStatus === 'final_shortlisted' && !blindMode && detail.candidatePii ? (
        <div className="space-y-2 rounded-lg border border-emerald-200 bg-emerald-50/40 p-4 dark:border-emerald-900 dark:bg-emerald-950/20">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold text-emerald-800 dark:text-emerald-300">
            <UserCheck className="size-4" /> Thông tin định danh (Đã mở khoá sau khi HR duyệt Shortlist)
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
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-dashed bg-muted/20 p-3.5 text-xs">
          <div className="flex items-center gap-2 text-muted-foreground">
            <Lock className="size-4 shrink-0" />
            <span>
              Chế độ Ẩn danh: Thông tin định danh (PII) và bản gốc PDF chỉ hiển thị sau khi HR Manager duyệt qua{' '}
              <strong className="text-foreground">Shortlist</strong> và cho phép mở PII.
            </span>
          </div>
        </div>
      )}
    </div>
  )
}
