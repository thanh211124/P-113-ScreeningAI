import {
  AlertTriangle,
  Award,
  BookOpen,
  Calendar,
  CheckCircle2,
  Copy,
  GitBranch,
  Lightbulb,
  Lock,
  MapPin,
  Quote,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Target,
  UserCheck,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import { isAdmin, isHRManager } from '@/constants/roles'
import { formatBarColor, formatScoreColor } from '@/features/screenings/screening-labels'
import { useAuth } from '@/hooks/use-auth'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { ScreeningDetail } from '@/types/api'

interface XaiAnalysisPaneProps {
  detail: ScreeningDetail
  blindMode?: boolean
  activeQuote: string | null
  onSelectQuote: (quote: string) => void
}

type EvidencePillar = 'skill' | 'experience' | 'education' | 'domain'

interface EvidenceLocation {
  section: string
  lineNumber: number | null
}

interface EvidenceMeta {
  pillars: Array<{ id: EvidencePillar; label: string; badgeClass: string }>
  matchedSkills: string[]
  location: EvidenceLocation
  grounded: boolean
}

const SECTION_PATTERNS: Array<{ label: string; regex: RegExp }> = [
  { label: 'Kinh nghiệm làm việc', regex: /^(?:work\s*experience|professional\s*experience|employment\s*history|experience|kinh\s*nghiệm(?:\s*làm\s*việc|\s*thực\s*tập)?|quá\s*trình\s*làm\s*việc|lịch\s*sử\s*công\s*việc|職務経歴)\b/i },
  { label: 'Dự án', regex: /^(?:professional\s*projects|personal\s*projects|key\s*projects|projects?|dự\s*án(?:\s*cá\s*nhân|\s*tiêu\s*biểu)?|参加プロジェクト)\b/i },
  { label: 'Kỹ năng chuyên môn', regex: /^(?:technical\s*skills|core\s*competencies|skills?(?:\s*summary)?|kỹ\s*năng(?:\s*chuyên\s*môn|\s*kỹ\s*thuật|\s*mềm)?|スキル)\b/i },
  { label: 'Học vấn & Chứng chỉ', regex: /^(?:education|academic\s*background|học\s*vấn|trình\s*độ\s*học\s*vấn|đào\s*tạo|certifications?|certificates?|awards?|chứng\s*chỉ|giải\s*thưởng|学歴)\b/i },
  { label: 'Tóm tắt / Mục tiêu', regex: /^(?:career\s*objective|career\s*summary|professional\s*summary|executive\s*summary|summary|objective|about\s*me|introduce|tóm\s*tắt|mục\s*tiêu|giới\s*thiệu)\b/i },
]

const PILLAR_STYLES: Record<EvidencePillar, { label: string; badgeClass: string }> = {
  skill: {
    label: 'Trụ cột 1 · Kỹ năng',
    badgeClass:
      'border-emerald-200 bg-emerald-50/90 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300',
  },
  experience: {
    label: 'Trụ cột 2 · Kinh nghiệm',
    badgeClass:
      'border-sky-200 bg-sky-50/90 text-sky-700 dark:border-sky-900 dark:bg-sky-950/50 dark:text-sky-300',
  },
  education: {
    label: 'Trụ cột 3 · Học vấn & Chứng chỉ',
    badgeClass:
      'border-violet-200 bg-violet-50/90 text-violet-700 dark:border-violet-900 dark:bg-violet-950/50 dark:text-violet-300',
  },
  domain: {
    label: 'Độ phù hợp Lĩnh vực',
    badgeClass:
      'border-amber-200 bg-amber-50/90 text-amber-800 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
  },
}

function normalizeWs(value: string): string {
  return value.trim().replace(/\s+/g, ' ').toLowerCase()
}

function detectSectionHeading(line: string): string | null {
  const cleaned = line.replace(/^[\s•●▪◦\-*–—>]+/, '').replace(/[:：]+$/, '').trim()
  if (!cleaned || cleaned.length > 65) return null
  for (const item of SECTION_PATTERNS) {
    if (item.regex.test(cleaned)) {
      return item.label
    }
  }
  return null
}

function locateQuoteInCv(quote: string, anonymizedText: string): EvidenceLocation {
  const nq = normalizeWs(quote)
  if (!nq || !anonymizedText) {
    return { section: 'Nội dung CV', lineNumber: null }
  }
  const lines = anonymizedText.split(/\r?\n/)
  let currentSection = 'Phần đầu CV'

  // 1. Exact/substring match on a single line
  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i] ?? ''
    const detected = detectSectionHeading(rawLine)
    if (detected) {
      currentSection = detected
    }
    const nl = normalizeWs(rawLine)
    if (nl && nl.includes(nq)) {
      return { section: currentSection, lineNumber: i + 1 }
    }
  }

  // 2. Multi-line match (quote spans 2 consecutive lines or partial phrase)
  const prefix = nq.slice(0, Math.min(32, nq.length))
  currentSection = 'Phần đầu CV'
  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i] ?? ''
    const detected = detectSectionHeading(rawLine)
    if (detected) {
      currentSection = detected
    }
    const windowText = normalizeWs(`${rawLine} ${lines[i + 1] ?? ''}`)
    if (windowText.includes(nq) || (prefix.length >= 12 && windowText.includes(prefix))) {
      return { section: currentSection, lineNumber: i + 1 }
    }
  }

  return { section: 'Nội dung CV', lineNumber: null }
}

function analyzeEvidenceQuote(
  quote: string,
  detail: ScreeningDetail,
  grounded: boolean,
): EvidenceMeta {
  const location = locateQuoteInCv(quote, detail.anonymizedText || '')
  const lower = quote.toLowerCase()

  const allSkills = [
    ...(detail.scoreBreakdown.matchedMandatorySkills ?? []),
    ...(detail.scoreBreakdown.matchedPreferredSkills ?? []),
  ]
  const matchedSkills = allSkills.filter((skill) => {
    const s = skill.trim().toLowerCase()
    return s.length >= 2 && lower.includes(s)
  })

  const pillarIds: EvidencePillar[] = []
  const hasEduKeyword =
    /(đại học|cao đẳng|cử nhân|kỹ sư|thạc sĩ|tiến sĩ|gpa|ielts|toeic|chứng chỉ|aws\s*certified|university|bachelor|master|degree|certificate)/i.test(
      quote,
    )
  const hasExpKeyword =
    /(kinh nghiệm|\d+\s*(?:năm|tháng|years?|months?)|0?\d\/20\d{2}|20\d{2}\s*[-–]|senior|lead|engineer|developer|phát triển|xây dựng|triển khai|vận hành|dự án|project)/i.test(
      quote,
    )
  const hasDomainKeyword =
    /(microservices|fintech|e-commerce|saas|banking|erp|crm|ai|llm|machine learning|backend|frontend|devops|cloud|kiến trúc|hệ thống)/i.test(
      quote,
    )

  if (matchedSkills.length > 0 || location.section === 'Kỹ năng chuyên môn') {
    pillarIds.push('skill')
  }
  if (location.section === 'Kinh nghiệm làm việc' || location.section === 'Dự án' || hasExpKeyword) {
    pillarIds.push('experience')
  }
  if (location.section === 'Học vấn & Chứng chỉ' || hasEduKeyword) {
    pillarIds.push('education')
  }
  if (hasDomainKeyword && pillarIds.length < 2) {
    pillarIds.push('domain')
  }
  if (pillarIds.length === 0) {
    pillarIds.push('domain')
  }

  return {
    pillars: pillarIds.slice(0, 2).map((id) => ({ id, ...PILLAR_STYLES[id] })),
    matchedSkills: matchedSkills.slice(0, 5),
    location,
    grounded,
  }
}

interface StructuredRationale {
  summary: string
  strengths: string[]
  concerns: string[]
  recommendation: string | null
  details: string[]
}

function buildEvidenceExplanation(
  meta: Pick<EvidenceMeta, 'pillars' | 'matchedSkills' | 'location'>,
): string {
  const loc =
    meta.location.lineNumber !== null
      ? `tại mục ${meta.location.section} (dòng ${meta.location.lineNumber})`
      : `tại mục ${meta.location.section}`
  if (meta.matchedSkills.length > 0) {
    return `Xác nhận trực tiếp kỹ năng JD (${meta.matchedSkills.join(', ')}) ${loc}.`
  }
  const primary = meta.pillars[0]?.id
  if (primary === 'experience') {
    return `Chứng minh vai trò, phạm vi công việc và kinh nghiệm thực chiến ${loc}.`
  }
  if (primary === 'education') {
    return `Xác thực nền tảng học vấn / bằng cấp hoặc chứng chỉ chuyên môn ${loc}.`
  }
  if (primary === 'skill') {
    return `Minh chứng năng lực kỹ thuật & công cụ chuyên môn ${loc}.`
  }
  return `Thể hiện mức độ phù hợp ngữ cảnh lĩnh vực & yêu cầu vị trí ${loc}.`
}

function parseStructuredRationale(raw: string, detail?: ScreeningDetail): StructuredRationale {
  // Bỏ đoạn "Dẫn chứng từ CV: ..." lặp lại ở cuối vì đã có thẻ Evidence Grounding riêng phía trên
  const cleaned = (raw || '')
    .replace(/\n?\s*Dẫn chứng(?: từ CV)?\s*[:：][\s\S]*$/i, '')
    .trim()

  const result: StructuredRationale = {
    summary: '',
    strengths: [],
    concerns: [],
    recommendation: null,
    details: [],
  }

  if (cleaned) {
    // 1. Hỗ trợ định dạng có tiêu đề rõ ràng từ prompt mới: Tổng quan / Điểm mạnh / Điểm cần lưu ý / Khuyến nghị
    const hasExplicitSections = /(?:^|\n)\s*(?:Tổng quan|Điểm mạnh|Điểm cần lưu ý|Khuyến nghị)\s*[:：]/i.test(cleaned)
    if (hasExplicitSections) {
      let currentSection: 'summary' | 'strengths' | 'concerns' | 'recommendation' | 'details' = 'summary'
      for (const rawLine of cleaned.split(/\r?\n/)) {
        const line = rawLine.trim()
        if (!line) continue
        const headingMatch = line.match(
          /^(?:\*\*)?(Tổng quan|Điểm mạnh|Điểm cần lưu ý|Khuyến nghị)(?:\*\*)?\s*[:：]\s*(.*)$/i,
        )
        if (headingMatch) {
          const heading = headingMatch[1].toLowerCase()
          const rest = headingMatch[2].trim()
          if (heading.includes('tổng quan')) currentSection = 'summary'
          else if (heading.includes('điểm mạnh')) currentSection = 'strengths'
          else if (heading.includes('lưu ý')) currentSection = 'concerns'
          else if (heading.includes('khuyến nghị')) currentSection = 'recommendation'
          if (rest) {
            if (currentSection === 'summary') result.summary = result.summary ? `${result.summary} ${rest}` : rest
            else if (currentSection === 'recommendation')
              result.recommendation = result.recommendation ? `${result.recommendation} ${rest}` : rest
            else if (currentSection === 'strengths') result.strengths.push(rest.replace(/^[\s•●▪◦\-*–—]+/, '').trim())
            else if (currentSection === 'concerns') result.concerns.push(rest.replace(/^[\s•●▪◦\-*–—]+/, '').trim())
          }
          continue
        }

        const item = line.replace(/^[\s•●▪◦\-*–—]+/, '').trim()
        if (!item) continue
        if (currentSection === 'summary') result.summary = result.summary ? `${result.summary} ${item}` : item
        else if (currentSection === 'strengths') result.strengths.push(item)
        else if (currentSection === 'concerns') result.concerns.push(item)
        else if (currentSection === 'recommendation')
          result.recommendation = result.recommendation ? `${result.recommendation} ${item}` : item
        else result.details.push(item)
      }
    } else {
      // 2. Fallback thông minh cho dữ liệu cũ dạng 1 đoạn văn plain text
      const rawChunks = cleaned
        .split(/\n+/)
        .flatMap((line) => {
          const stripped = line.replace(/^[\s•●▪◦\-*–—]+/, '').trim()
          if (!stripped) return []
          if (stripped.length > 120) {
            return stripped
              .split(/(?<=[.!?])\s+(?=[A-ZÀ-Ỹ0-9])/)
              .map((s) => s.trim())
              .filter(Boolean)
          }
          return [stripped]
        })

      if (rawChunks.length > 0) {
        result.summary = rawChunks[0]
        const concernRe =
          /(thiếu|chưa có|chưa đạt|hạn chế|chồng lấn|khoảng trống|vượt trần|vượt ngân sách|yếu|rủi ro|cần kiểm chứng|cần làm rõ|lưu ý|không đạt|tuy nhiên|nhưng)/i
        const strengthRe =
          /(phù hợp|đáp ứng|thành thạo|nổi bật|mạnh|tốt|kinh nghiệm|đạt|khớp|sát với|chứng chỉ|vững|xuất sắc)/i
        const recRe = /(khuyến nghị|đề xuất|nên mời|phỏng vấn|cân nhắc)/i

        for (const item of rawChunks.slice(1)) {
          if (recRe.test(item) && !result.recommendation) {
            result.recommendation = item
          } else if (concernRe.test(item)) {
            result.concerns.push(item)
          } else if (strengthRe.test(item)) {
            result.strengths.push(item)
          } else {
            result.details.push(item)
          }
        }
      }
    }
  }

  // 3. Bổ sung bullet định lượng từ scoreBreakdown nếu dữ liệu cũ chỉ có 1-2 câu quá sơ sài
  if (detail) {
    if (result.strengths.length === 0) {
      if (detail.scoreBreakdown.matchedMandatorySkills.length > 0) {
        result.strengths.push(
          `Đáp ứng ${detail.scoreBreakdown.matchedMandatorySkills.length} kỹ năng bắt buộc: ${detail.scoreBreakdown.matchedMandatorySkills.slice(0, 6).join(', ')}.`,
        )
      }
      if (detail.parsedCv.totalExperienceYears > 0 || detail.parsedCv.highestEducation) {
        result.strengths.push(
          `Kinh nghiệm xác minh: ${detail.parsedCv.totalExperienceYears} năm · Học vấn: ${detail.parsedCv.highestEducation || 'Chưa rõ'}.`,
        )
      }
    }
    if (result.concerns.length === 0) {
      if (detail.scoreBreakdown.missingMandatorySkills.length > 0) {
        result.concerns.push(
          `Còn thiếu kỹ năng bắt buộc theo JD: ${detail.scoreBreakdown.missingMandatorySkills.join(', ')}.`,
        )
      }
      if (detail.flags.anomalies.length > 0) {
        result.concerns.push(detail.flags.anomalies[0])
      }
    }
  }

  return result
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

const AGENT_NODE_LABELS: Record<string, string> = {
  hard_knockout_gate: '1. Hard Knockout Gate',
  short_circuit_reject: 'Ngắt sớm (0 token)',
  retrieve_jd_benchmark: '2. Truy xuất RAG JD chuẩn',
  semantic_score: '3. Chấm ngữ nghĩa LLM',
  verify_evidence: '4. Kiểm duyệt trích dẫn CV',
  self_repair_evidence: '4b. Tự sửa trích dẫn (Self-Repair)',
  compute_weighted_verdict: '5. Tính điểm trọng số (Python)',
}

function AgentRagAuditCard({ scoreBreakdown }: { scoreBreakdown: ScreeningDetail['scoreBreakdown'] }) {
  const ragRefs = scoreBreakdown.ragReferences ?? []
  const agentTrace = scoreBreakdown.agentTrace ?? []
  const xaiWarnings = scoreBreakdown.xaiWarnings ?? []
  if (ragRefs.length === 0 && agentTrace.length === 0 && xaiWarnings.length === 0) return null

  return (
    <div className="space-y-3 rounded-lg border bg-muted/15 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-sm font-semibold">
          <GitBranch className="size-4 text-primary" />
          Kiểm toán LangGraph Agent &amp; RAG JD chuẩn
        </h3>
        {scoreBreakdown.orchestrator && (
          <Badge variant="outline" className="font-mono text-[10px]">
            {scoreBreakdown.orchestrator}
          </Badge>
        )}
      </div>

      {xaiWarnings.length > 0 && (
        <div className="space-y-1 rounded-md border border-amber-200/90 bg-amber-50/60 p-2.5 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
          <div className="flex items-center gap-1.5 font-semibold text-amber-800 dark:text-amber-300">
            <AlertTriangle className="size-3.5 shrink-0" />
            Cảnh báo kiểm duyệt dẫn chứng (XAI Grounding)
          </div>
          <ul className="list-disc space-y-0.5 pl-4 text-[11px] leading-relaxed">
            {xaiWarnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {ragRefs.length > 0 && (
        <div className="space-y-1.5">
          <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <BookOpen className="size-3.5" />
            Nguồn tham chiếu Thư viện JD chuẩn (RAG)
          </div>
          <div className="space-y-1.5">
            {ragRefs.map((ref) => (
              <div
                key={ref.slug}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border bg-background/80 px-2.5 py-2 text-xs"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="font-medium text-foreground">{ref.title}</div>
                  <div className="text-[11px] text-muted-foreground">
                    {ref.domain} · Cấp bậc: <span className="uppercase">{ref.level}</span>
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <Badge variant="secondary" className="font-mono text-[10px]">
                    {Math.round(ref.similarity * 100)}% khớp
                  </Badge>
                  <Badge variant="outline" className="font-mono text-[10px] text-muted-foreground">
                    {ref.retrievalMode}
                  </Badge>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {agentTrace.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-xs font-medium text-muted-foreground">Lộ trình điều phối LangGraph</div>
          <ol className="space-y-1 text-xs">
            {agentTrace.map((step, idx) => (
              <li
                key={`${step.node}-${idx}`}
                className="flex items-start justify-between gap-2 rounded border bg-background/70 px-2.5 py-1.5"
              >
                <div className="min-w-0">
                  <span className="font-medium text-foreground">{AGENT_NODE_LABELS[step.node] ?? step.node}</span>
                  {step.detail && <p className="text-[11px] leading-snug text-muted-foreground">{step.detail}</p>}
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <Badge variant="outline" className="font-mono text-[10px]">
                    {step.status}
                  </Badge>
                  <span className="font-mono text-[10px] tabular-nums text-muted-foreground">
                    {step.durationMs.toFixed(0)}ms
                  </span>
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  )
}

export { AgentRagAuditCard, analyzeEvidenceQuote, buildEvidenceExplanation, parseStructuredRationale }

export default function XaiAnalysisPane({
  detail,
  blindMode = true,
  activeQuote,
  onSelectQuote,
}: XaiAnalysisPaneProps) {
  const { user } = useAuth()
  const canCheck = isHRManager(user?.role) || isAdmin(user?.role)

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

  const normalizedAnonText = normalizeWs(detail.anonymizedText || '')
  const unverifiedSet = new Set(detail.scoreBreakdown.unverifiedEvidenceQuotes ?? [])

  function isQuoteGrounded(quote: string): boolean {
    if (unverifiedSet.has(quote)) return false
    const nq = normalizeWs(quote)
    return nq.length >= 4 && normalizedAnonText.includes(nq)
  }

  const structuredRationale = parseStructuredRationale(detail.aiRationale || '', detail)

  return (
    <div className="space-y-5">
      {/* Pass vòng CV — Chỉ hiển thị cho HR Manager / Admin (Checker) */}
      {canCheck && detail.hitlStatus === 'final_shortlisted' && (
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

      {/* Verbatim Evidence Quotes — Explicit Pillar Mapping + Exact CV Location */}
      <div className="space-y-3 rounded-lg border p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <Quote className="size-4 text-primary" /> Bằng chứng trích dẫn từ CV (Evidence Grounding)
          </h3>
          {detail.scoreBreakdown.evidenceQuotes.length > 0 && (
            <span className="text-[11px] text-muted-foreground">Bấm trích dẫn để nhảy tới &amp; highlight trên CV</span>
          )}
        </div>

        {detail.scoreBreakdown.evidenceQuotes.length > 0 ? (
          <div className="space-y-2.5">
            {detail.scoreBreakdown.evidenceQuotes.map((quote, idx) => {
              const isSelected = activeQuote === quote
              const meta = analyzeEvidenceQuote(quote, detail, isQuoteGrounded(quote))
              return (
                <div
                  key={idx}
                  className={cn(
                    'rounded-lg border p-3 transition-colors',
                    isSelected
                      ? 'border-primary bg-primary/5 ring-1 ring-primary/40'
                      : meta.grounded
                        ? 'border-border/80 bg-muted/20 hover:bg-muted/40'
                        : 'border-amber-300/80 bg-amber-50/40 dark:border-amber-900/60 dark:bg-amber-950/20',
                  )}
                >
                  {/* Row 1: Chứng minh cho phần nào + Vị trí cụ thể ở đâu trong CV */}
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {meta.pillars.map((pillar) => (
                        <Badge
                          key={pillar.id}
                          variant="outline"
                          className={cn('h-5 px-2 text-[10px] font-medium', pillar.badgeClass)}
                        >
                          <Target className="mr-1 size-2.5 shrink-0" />
                          Chứng minh: {pillar.label}
                        </Badge>
                      ))}
                      <Badge
                        variant="secondary"
                        className="h-5 gap-1 px-2 text-[10px] font-normal text-muted-foreground"
                        title="Vị trí trích xuất trong văn bản CV"
                      >
                        <MapPin className="size-2.5 shrink-0" />
                        {meta.location.section}
                        {meta.location.lineNumber !== null ? ` · Dòng ${meta.location.lineNumber}` : ''}
                      </Badge>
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

                  {/* Row 2: Verbatim quote */}
                  <button
                    type="button"
                    onClick={() => onSelectQuote(quote)}
                    className={cn(
                      'w-full rounded-md border-l-2 border-primary/60 bg-background/80 px-3 py-2 text-left text-xs leading-relaxed text-foreground transition-colors hover:bg-background',
                      isSelected && 'border-primary font-medium',
                    )}
                  >
                    &ldquo;{quote}&rdquo;
                  </button>

                  {/* Row 2b: Giải thích ngắn dẫn chứng này chứng minh cụ thể điều gì & ở đâu */}
                  <p className="mt-1.5 text-[11px] leading-relaxed text-muted-foreground">
                    {buildEvidenceExplanation(meta)}
                  </p>

                  {/* Row 3: Grounding verification + Specific matched skills */}
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    {meta.grounded ? (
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

                    {meta.matchedSkills.length > 0 && (
                      <span className="text-[10px] text-muted-foreground">
                        Khớp từ khóa:{' '}
                        <strong className="font-medium text-foreground">{meta.matchedSkills.join(', ')}</strong>
                      </span>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">Chưa có câu trích dẫn nguyên văn từ CV.</p>
        )}
      </div>

      {/* Structured AI Rationale — Easy to scan instead of a plain text wall */}
      <div className="space-y-3 rounded-lg border p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <Lightbulb className="size-4 text-amber-500" /> Giải thích của AI (AI Rationale)
          </h3>
          <span className="text-[11px] text-muted-foreground">
            Độ tin cậy: {Math.round(detail.confidenceScore * 100)}%
          </span>
        </div>

        {structuredRationale.summary ? (
          <div className="space-y-3">
            {/* Nhận định tổng quan */}
            <div className="rounded-md border border-border/80 bg-muted/30 p-3">
              <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                Nhận định tổng quan
              </div>
              <p className="text-xs leading-relaxed text-foreground">{structuredRationale.summary}</p>
            </div>

            {/* Điểm mạnh / Khớp tiêu chí */}
            {structuredRationale.strengths.length > 0 && (
              <div className="rounded-md border border-emerald-200/80 bg-emerald-50/40 p-3 dark:border-emerald-900/60 dark:bg-emerald-950/20">
                <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-emerald-800 dark:text-emerald-300">
                  <CheckCircle2 className="size-3.5 shrink-0" />
                  Điểm mạnh &amp; Tiêu chí đáp ứng
                </div>
                <ul className="space-y-1.5 text-xs leading-relaxed text-emerald-950/90 dark:text-emerald-100/90">
                  {structuredRationale.strengths.map((item, idx) => (
                    <li key={idx} className="flex items-start gap-2">
                      <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-emerald-500" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Điểm cần lưu ý / Khoảng trống */}
            {structuredRationale.concerns.length > 0 && (
              <div className="rounded-md border border-amber-200/80 bg-amber-50/40 p-3 dark:border-amber-900/60 dark:bg-amber-950/20">
                <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-amber-800 dark:text-amber-300">
                  <AlertTriangle className="size-3.5 shrink-0" />
                  Điểm cần lưu ý &amp; Khoảng trống
                </div>
                <ul className="space-y-1.5 text-xs leading-relaxed text-amber-950/90 dark:text-amber-100/90">
                  {structuredRationale.concerns.map((item, idx) => (
                    <li key={idx} className="flex items-start gap-2">
                      <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-amber-500" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Khuyến nghị hành động */}
            {structuredRationale.recommendation && (
              <div className="rounded-md border border-sky-200/80 bg-sky-50/40 p-3 dark:border-sky-900/60 dark:bg-sky-950/20">
                <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-sky-800 dark:text-sky-300">
                  <Sparkles className="size-3.5 shrink-0" />
                  Khuyến nghị thẩm định
                </div>
                <p className="text-xs leading-relaxed text-sky-950/90 dark:text-sky-100/90">
                  {structuredRationale.recommendation}
                </p>
              </div>
            )}

            {/* Ý phân tích bổ sung */}
            {structuredRationale.details.length > 0 && (
              <div className="space-y-1.5 px-1">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                  Chi tiết đánh giá
                </div>
                <ul className="space-y-1.5 text-xs leading-relaxed text-muted-foreground">
                  {structuredRationale.details.map((item, idx) => (
                    <li key={idx} className="flex items-start gap-2">
                      <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-muted-foreground/60" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">Chưa có lý giải.</p>
        )}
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

      {/* RAG Standard JD References & LangGraph Agent Trace */}
      <AgentRagAuditCard scoreBreakdown={detail.scoreBreakdown} />

      {/* Candidate PII (Unlocked ONLY for HR Manager / Admin when FINAL_SHORTLISTED and Ẩn danh is turned off) */}
      {canCheck && detail.hitlStatus === 'final_shortlisted' && !blindMode && detail.candidatePii ? (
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
              Chế độ Ẩn danh: Thông tin định danh (PII) và bản gốc PDF chỉ hiển thị cho HR Manager sau khi duyệt qua{' '}
              <strong className="text-foreground">Shortlist</strong>.
            </span>
          </div>
        </div>
      )}
    </div>
  )
}
