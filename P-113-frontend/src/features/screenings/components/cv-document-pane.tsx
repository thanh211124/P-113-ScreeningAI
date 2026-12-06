import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  Award,
  Download,
  ExternalLink,
  FileText,
  Highlighter,
  Image as ImageIcon,
  Lock,
  RotateCw,
  Search,
  ShieldCheck,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Spinner } from '@/components/ui/spinner'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import CertificateCheckPanel from '@/features/screenings/components/certificate-check-panel'
import { CERT_CHECK_STATUS_META } from '@/features/screenings/screening-labels'
import { getErrorMessage } from '@/api/api-error'
import { useOriginalResumeFile } from '@/hooks/use-screenings'
import { cn } from '@/lib/utils'
import type { ScreeningDetail } from '@/types/api'

interface CvDocumentPaneProps {
  campaignId: string
  detail: ScreeningDetail
  open: boolean
  blindMode?: boolean
  canCheck?: boolean
  canViewOriginal?: boolean
  activeTab: 'original' | 'anonymized'
  onTabChange: (tab: 'original' | 'anonymized') => void
  activeQuote: string | null
  onClearActiveQuote: () => void
}

type HighlightKind = 'active' | 'search' | 'quote' | 'skill' | null

interface TextSegment {
  text: string
  highlightType: HighlightKind
}

function toFlexibleRegexSource(phrase: string): string {
  const escaped = phrase.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return escaped.replace(/\s+/g, '\\s+')
}

function normalizeWhitespace(s: string): string {
  return s.trim().replace(/\s+/g, ' ').toLowerCase()
}

function buildHighlightedSegments(
  text: string,
  quotes: string[],
  skills: string[],
  activeQuote: string | null,
  searchTerm: string,
): { segments: TextSegment[]; matchedQuoteCount: number } {
  if (!text) return { segments: [], matchedQuoteCount: 0 }

  const normalizedText = normalizeWhitespace(text)
  let matchedQuoteCount = 0
  for (const q of quotes) {
    const nq = normalizeWhitespace(q)
    if (nq.length >= 4 && normalizedText.includes(nq)) {
      matchedQuoteCount += 1
    }
  }

  const patterns: Array<{ source: string; norm: string; type: Exclude<HighlightKind, null>; weight: number }> = []
  if (activeQuote && activeQuote.trim().length >= 3) {
    patterns.push({
      source: toFlexibleRegexSource(activeQuote),
      norm: normalizeWhitespace(activeQuote),
      type: 'active',
      weight: 1000 + activeQuote.length,
    })
  }
  if (searchTerm.trim().length >= 2) {
    patterns.push({
      source: toFlexibleRegexSource(searchTerm),
      norm: normalizeWhitespace(searchTerm),
      type: 'search',
      weight: 800 + searchTerm.length,
    })
  }
  for (const q of quotes) {
    const trimmed = q.trim()
    if (trimmed.length >= 4 && normalizeWhitespace(trimmed) !== normalizeWhitespace(activeQuote ?? '')) {
      patterns.push({
        source: toFlexibleRegexSource(trimmed),
        norm: normalizeWhitespace(trimmed),
        type: 'quote',
        weight: 400 + trimmed.length,
      })
    }
  }
  for (const s of skills) {
    const trimmed = s.trim()
    if (trimmed.length >= 2) {
      patterns.push({
        source: toFlexibleRegexSource(trimmed),
        norm: normalizeWhitespace(trimmed),
        type: 'skill',
        weight: trimmed.length,
      })
    }
  }

  if (patterns.length === 0) {
    return { segments: [{ text, highlightType: null }], matchedQuoteCount }
  }

  patterns.sort((a, b) => b.weight - a.weight)
  const typeByNorm = new Map<string, Exclude<HighlightKind, null>>()
  for (const p of patterns) {
    if (!typeByNorm.has(p.norm)) {
      typeByNorm.set(p.norm, p.type)
    }
  }

  const regex = new RegExp(`(${patterns.map((p) => p.source).join('|')})`, 'gi')
  const parts = text.split(regex)
  const segments = parts
    .filter((part) => part.length > 0)
    .map((part) => ({
      text: part,
      highlightType: typeByNorm.get(normalizeWhitespace(part)) ?? null,
    }))

  return { segments, matchedQuoteCount }
}

export default function CvDocumentPane({
  campaignId,
  detail,
  open,
  blindMode = true,
  canCheck = false,
  canViewOriginal = false,
  activeTab,
  onTabChange,
  activeQuote,
  onClearActiveQuote,
}: CvDocumentPaneProps) {
  const [selectedFileKeyByScreening, setSelectedFileKeyByScreening] = useState<Record<string, string | null>>({})
  const [imageZoom, setImageZoom] = useState(100)
  const [imageRotation, setImageRotation] = useState(0)
  const [cvSearch, setCvSearch] = useState('')
  const activeMarkRef = useRef<HTMLElement | null>(null)

  const canPreviewPdf = canViewOriginal || Boolean(detail.s3Key)
  const effectiveTab: 'original' | 'anonymized' = canPreviewPdf ? activeTab : 'anonymized'
  const activeS3Key = selectedFileKeyByScreening[detail.id] ?? null
  const originalFileQuery = useOriginalResumeFile(
    campaignId,
    open ? detail.id : null,
    open && effectiveTab === 'original' && Boolean(detail.s3Key),
    activeS3Key,
    detail.hitlStatus,
  )
  const isRedactedDocument =
    originalFileQuery.data?.isRedacted ??
    (originalFileQuery.data?.redactionMode
      ? originalFileQuery.data.redactionMode === 'redacted'
      : detail.hitlStatus !== 'final_shortlisted')

  const { segments, matchedQuoteCount } = useMemo(
    () =>
      buildHighlightedSegments(
        detail.anonymizedText || '',
        detail.scoreBreakdown.evidenceQuotes,
        detail.scoreBreakdown.matchedMandatorySkills,
        activeQuote,
        cvSearch,
      ),
    [
      detail.anonymizedText,
      detail.scoreBreakdown.evidenceQuotes,
      detail.scoreBreakdown.matchedMandatorySkills,
      activeQuote,
      cvSearch,
    ],
  )

  useEffect(() => {
    if (effectiveTab === 'anonymized' && activeQuote && activeMarkRef.current) {
      activeMarkRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }, [effectiveTab, activeQuote])

  const mime = (originalFileQuery.data?.mimeType ?? '').toLowerCase()
  const fname = (originalFileQuery.data?.fileName ?? detail.originalFilename ?? '').toLowerCase()
  const isPdf = mime.includes('pdf') || fname.endsWith('.pdf')
  const isImage =
    mime.startsWith('image/') ||
    fname.endsWith('.png') ||
    fname.endsWith('.jpg') ||
    fname.endsWith('.jpeg') ||
    fname.endsWith('.webp') ||
    fname.endsWith('.gif')

  function handleSelectFileKey(key: string | null) {
    setSelectedFileKeyByScreening((prev) => ({ ...prev, [detail.id]: key }))
    setImageZoom(100)
    setImageRotation(0)
  }

  let hasAssignedActiveRef = false

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden bg-muted/10">
      <Tabs
        value={effectiveTab}
        onValueChange={(v) => {
          if (canPreviewPdf) {
            onTabChange(v as 'original' | 'anonymized')
          } else {
            onTabChange('anonymized')
          }
        }}
        className="flex h-full min-h-0 flex-1 flex-col gap-0"
      >
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b bg-background px-4 py-2.5">
          {canPreviewPdf ? (
            <TabsList className="h-8">
              <TabsTrigger value="original" className="text-xs">
                {isImage ? <ImageIcon className="mr-1 size-3.5" /> : <FileText className="mr-1 size-3.5" />}
                {isRedactedDocument ? 'CV ẩn danh (PDF)' : 'CV gốc (PDF / Ảnh)'}
              </TabsTrigger>
              <TabsTrigger value="anonymized" className="text-xs">
                <Highlighter className="mr-1 size-3.5" />
                Văn bản ẩn danh & Highlight
              </TabsTrigger>
            </TabsList>
          ) : (
            <div className="inline-flex h-8 items-center gap-1.5 rounded-md border bg-muted/40 px-3 text-xs font-medium text-foreground">
              <Highlighter className="size-3.5 text-primary" />
              <span>Văn bản ẩn danh & Highlight</span>
            </div>
          )}

          <div className="flex items-center gap-1.5">
            {isRedactedDocument ? (
              <Badge
                variant="outline"
                className="h-7 gap-1.5 border-amber-200 bg-amber-50/80 px-2.5 text-[11px] font-medium text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300"
                title="Contact details unlock upon Shortlist Approval."
              >
                <Lock className="size-3 shrink-0" />
                <span>Masked Mode (PII Redacted)</span>
              </Badge>
            ) : (
              <Badge
                variant="outline"
                className="h-7 gap-1.5 border-emerald-200 bg-emerald-50/80 px-2.5 text-[11px] font-medium text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300"
                title="Shortlist approved — full original CV with PII unlocked."
              >
                <ShieldCheck className="size-3 shrink-0" />
                <span>Verified (Full PII Unmasked)</span>
              </Badge>
            )}

            {canPreviewPdf && (
              <>
                {effectiveTab === 'original' && isImage && originalFileQuery.data && (
                  <div className="flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-xs">
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="size-6"
                      onClick={() => setImageZoom((z) => Math.max(50, z - 25))}
                      title="Thu nhỏ"
                    >
                      <ZoomOut className="size-3.5" />
                    </Button>
                    <span className="min-w-10 text-center font-mono text-[11px]">{imageZoom}%</span>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="size-6"
                      onClick={() => setImageZoom((z) => Math.min(250, z + 25))}
                      title="Phóng to"
                    >
                      <ZoomIn className="size-3.5" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="size-6"
                      onClick={() => setImageRotation((r) => (r + 90) % 360)}
                      title="Xoay 90°"
                    >
                      <RotateCw className="size-3.5" />
                    </Button>
                  </div>
                )}

                {originalFileQuery.data?.downloadUrl && (
                  <Button variant="outline" size="sm" className="h-8 text-xs" asChild>
                    <a href={originalFileQuery.data.downloadUrl} target="_blank" rel="noopener noreferrer">
                      <ExternalLink className="mr-1 size-3.5" /> Mở tab mới
                    </a>
                  </Button>
                )}
              </>
            )}
          </div>
        </div>

        {/* Tab 1: Original PDF / Image Viewer */}
        <TabsContent
          value="original"
          className="mt-0 flex min-h-0 flex-1 flex-col gap-2.5 overflow-hidden p-3 data-[state=inactive]:hidden"
        >
          {blindMode && !detail.candidatePii && (
            <div className="flex shrink-0 items-center justify-between gap-2 rounded-md border bg-muted/40 px-3 py-1.5 text-[11px] text-muted-foreground">
              <span className="flex items-center gap-1.5">
                {canCheck ? (
                  <ShieldCheck className="size-3.5 shrink-0 text-primary" />
                ) : (
                  <Lock className="size-3.5 shrink-0 text-amber-600" />
                )}
                Đối chiếu CV gốc XAI (Tên file đã mã hoá ẩn danh & ghi nhận Audit Log) — bấm trích dẫn bên phải để
                highlight.
              </span>
              <Button
                type="button"
                variant="link"
                size="sm"
                className="h-auto p-0 text-[11px]"
                onClick={() => onTabChange('anonymized')}
              >
                Chuyển sang ẩn danh & Highlight
              </Button>
            </div>
          )}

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

          <div className="relative min-h-0 flex-1">
            {originalFileQuery.isLoading ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
                <Spinner className="size-6" />
                <span>Đang tải CV gốc từ Object Storage...</span>
              </div>
            ) : originalFileQuery.isError ? (
              <div className="flex h-full flex-col items-center justify-center gap-3 rounded-lg border border-dashed p-6 text-center">
                <AlertTriangle className="size-8 text-amber-500" />
                <div className="space-y-1">
                  <p className="text-sm font-medium">Không tải được file gốc từ Object Storage</p>
                  <p className="text-xs text-muted-foreground">
                    {getErrorMessage(
                      originalFileQuery.error,
                      'Kiểm tra cấu hình S3/R2 trong .env hoặc chuyển sang tab Văn bản ẩn danh & Highlight.',
                    )}
                  </p>
                </div>
                <Button variant="outline" size="sm" onClick={() => onTabChange('anonymized')}>
                  Xem văn bản ẩn danh & Highlight
                </Button>
              </div>
            ) : originalFileQuery.data ? (
              isPdf ? (
                <iframe
                  title={originalFileQuery.data.fileName}
                  src={`${originalFileQuery.data.downloadUrl}#navpanes=0&view=FitH`}
                  className="absolute inset-0 h-full w-full rounded-md border bg-background"
                />
              ) : isImage ? (
                <ScrollArea className="absolute inset-0 h-full w-full rounded-md border bg-muted/30 p-4">
                  <div className="flex min-h-full items-center justify-center">
                    <img
                      src={originalFileQuery.data.downloadUrl}
                      alt={originalFileQuery.data.fileName}
                      style={{
                        width: `${imageZoom}%`,
                        transform: `rotate(${imageRotation}deg)`,
                      }}
                      className="max-w-none rounded border shadow-sm transition-transform"
                    />
                  </div>
                </ScrollArea>
              ) : (
                <div className="flex h-full flex-col items-center justify-center gap-4 rounded-lg border border-dashed p-6 text-center">
                  <FileText className="size-10 text-primary" />
                  <div className="space-y-1">
                    <p className="text-sm font-medium">{originalFileQuery.data.fileName}</p>
                    <p className="text-xs text-muted-foreground">
                      Trình duyệt không xem trực tiếp định dạng {originalFileQuery.data.mimeType}. Tải file gốc hoặc xem
                      văn bản đã bóc tách kèm highlight bằng chứng.
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <Button size="sm" asChild>
                      <a href={originalFileQuery.data.downloadUrl} target="_blank" rel="noopener noreferrer">
                        <Download className="mr-1.5 size-4" /> Tải file gốc
                      </a>
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => onTabChange('anonymized')}>
                      Xem văn bản & Highlight
                    </Button>
                  </div>
                </div>
              )
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-2 text-xs text-muted-foreground">
                <p>Chưa có file gốc trên Object Storage.</p>
                <Button variant="outline" size="sm" onClick={() => onTabChange('anonymized')}>
                  Xem văn bản ẩn danh
                </Button>
              </div>
            )}
          </div>
        </TabsContent>

        {/* Tab 2: Highlighted Anonymized CV Text + In-CV Search */}
        <TabsContent
          value="anonymized"
          className="mt-0 flex min-h-0 flex-1 flex-col gap-2 overflow-hidden p-4 data-[state=inactive]:hidden"
        >
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-md border bg-background px-3 py-2 text-[11px]">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge
                variant="outline"
                className="border-amber-300 bg-amber-100 text-amber-900 dark:border-amber-800 dark:bg-amber-950/60 dark:text-amber-200"
              >
                Trích dẫn khớp: {matchedQuoteCount}/{detail.scoreBreakdown.evidenceQuotes.length}
              </Badge>
              <Badge
                variant="outline"
                className="border-emerald-300 bg-emerald-100 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-200"
              >
                Kỹ năng JD ({detail.scoreBreakdown.matchedMandatorySkills.length})
              </Badge>
              {activeQuote && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-6 px-2 text-[11px]"
                  onClick={onClearActiveQuote}
                >
                  <X className="mr-1 size-3" /> Bỏ chọn trích dẫn
                </Button>
              )}
            </div>

            <div className="relative w-44">
              <Search className="pointer-events-none absolute left-2 top-1.5 size-3.5 text-muted-foreground" />
              <Input
                value={cvSearch}
                onChange={(e) => setCvSearch(e.target.value)}
                placeholder="Tìm từ khoá trong CV..."
                className="h-7 pl-7 pr-6 text-xs"
              />
              {cvSearch && (
                <button
                  type="button"
                  onClick={() => setCvSearch('')}
                  className="absolute right-1.5 top-1.5 text-muted-foreground hover:text-foreground"
                  aria-label="Xoá tìm kiếm"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </div>
          </div>

          <ScrollArea className="min-h-0 flex-1 rounded-md border bg-background p-4">
            <div className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-foreground">
              {segments.length === 0
                ? 'Không có dữ liệu văn bản.'
                : segments.map((seg, idx) => {
                    if (!seg.highlightType) return <span key={idx}>{seg.text}</span>
                    const isFirstActive = seg.highlightType === 'active' && !hasAssignedActiveRef
                    if (isFirstActive) hasAssignedActiveRef = true
                    return (
                      <mark
                        key={idx}
                        ref={isFirstActive ? activeMarkRef : undefined}
                        className={cn(
                          'rounded px-0.5 py-0.5 text-foreground',
                          seg.highlightType === 'active' && 'bg-primary/25 font-semibold ring-2 ring-primary',
                          seg.highlightType === 'search' && 'bg-sky-200/90 font-medium dark:bg-sky-900/70',
                          seg.highlightType === 'quote' && 'bg-amber-200/80 dark:bg-amber-900/60',
                          seg.highlightType === 'skill' && 'bg-emerald-200/70 dark:bg-emerald-900/50',
                        )}
                      >
                        {seg.text}
                      </mark>
                    )
                  })}
            </div>
          </ScrollArea>
        </TabsContent>
      </Tabs>
    </div>
  )
}
