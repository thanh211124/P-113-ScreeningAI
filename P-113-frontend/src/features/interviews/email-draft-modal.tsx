import { useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  ExternalLink,
  FileUp,
  Info,
  Pencil,
  Save,
  Send,
  ShieldCheck,
  Star,
  Unlock,
  X,
  XCircle,
} from 'lucide-react'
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
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { sendStatelessEmailDraft } from '@/api/interview-emails'
import { getErrorMessage, normalizeError } from '@/api/api-error'
import { isAdmin, isHRManager } from '@/constants/roles'
import { useAuth } from '@/hooks/use-auth'
import { cn } from '@/lib/utils'
import EmailTemplateReviewDialog from '@/features/interviews/email-template-review-dialog'
import EmailTemplateUploadDialog from '@/features/interviews/email-template-upload-dialog'
import {
  BUILTIN_EMAIL_TEMPLATES,
  DEFAULT_INTERVIEWER_OPTIONS,
  getLocalInterviewDraft,
  getLocalUploadedTemplates,
  saveLocalInterviewDraft,
  type LocalInterviewDraftRecord,
} from '@/features/interviews/local-draft-storage'
import type { ApiError } from '@/types/api'
import type { EmailDraft, EmailTemplate, EmailTemplatePreview } from '@/types/interview-emails'

interface EmailDraftModalProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  screeningId: string
  maskedCode: string
  candidateName?: string
  candidateEmail?: string
  positionTitle?: string
  onRevealContact?: () => Promise<{ fullName: string; email: string }>
  onSent?: () => void
}

type RoundKey = 'round1' | 'round2' | 'final'

interface RoundTimeRange {
  start: string
  end: string
}

const ROUND_META: Record<RoundKey, { label: string; durationMins: number; defaultStart: string; defaultEnd: string }> = {
  round1: { label: 'Vòng 1', durationMins: 45, defaultStart: '09:00', defaultEnd: '09:45' },
  round2: { label: 'Vòng 2', durationMins: 60, defaultStart: '10:15', defaultEnd: '11:15' },
  final: { label: 'Vòng Cuối', durationMins: 45, defaultStart: '11:30', defaultEnd: '12:15' },
}

const ROUND_ORDER: RoundKey[] = ['round1', 'round2', 'final']
const WEEKDAY_VI = ['Chủ Nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy'] as const
const FAVORITES_STORAGE_KEY = 'p113_favorite_email_templates'

const ROLE_LABELS: Record<string, string> = {
  admin: 'Admin',
  hr_manager: 'HR Manager',
  recruiter: 'Recruiter',
}

const TIME_OPTIONS_24H: string[] = (() => {
  const opts: string[] = []
  for (let h = 7; h <= 20; h++) {
    for (let m = 0; m < 60; m += 15) {
      opts.push(`${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`)
    }
  }
  return opts
})()

function addMinutesToTime(hhmm: string, mins: number): string {
  const [hStr, mStr] = hhmm.split(':')
  const total = Math.min(20 * 60 + 45, Number(hStr) * 60 + Number(mStr) + mins)
  const nh = String(Math.floor(total / 60)).padStart(2, '0')
  const nm = String(total % 60).padStart(2, '0')
  return `${nh}:${nm}`
}

function diffMinutes(start: string, end: string): number {
  const [sh, sm] = start.split(':').map(Number)
  const [eh, em] = end.split(':').map(Number)
  return eh * 60 + em - (sh * 60 + sm)
}

function formatDateVi(yyyyMmDd: string): { weekday: string; ddmmyyyy: string; full: string; daysRemaining: number } {
  const parts = yyyyMmDd.split('-').map(Number)
  if (parts.length !== 3 || parts.some(Number.isNaN)) {
    return { weekday: '', ddmmyyyy: yyyyMmDd, full: yyyyMmDd, daysRemaining: 0 }
  }
  const [y, m, d] = parts
  const dt = new Date(Date.UTC(y, m - 1, d))
  const now = new Date()
  const todayUtc = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
  const daysRemaining = Math.round((dt.getTime() - todayUtc) / (24 * 3600 * 1000))
  const weekday = WEEKDAY_VI[dt.getUTCDay()] ?? ''
  const ddmmyyyy = `${String(d).padStart(2, '0')}/${String(m).padStart(2, '0')}/${y}`
  return { weekday, ddmmyyyy, full: `${weekday}, ${ddmmyyyy}`, daysRemaining }
}

function defaultSlotDate(): string {
  const d = new Date(Date.now() + 48 * 3600 * 1000)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function isoToLocalHhmmGmt7(iso: string): string {
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return '09:00'
  const gmt7 = new Date(dt.getTime() + 7 * 3600 * 1000)
  const hh = String(gmt7.getUTCHours()).padStart(2, '0')
  const mm = String(Math.floor(gmt7.getUTCMinutes() / 15) * 15).padStart(2, '0')
  return `${hh}:${mm}`
}

function isoToLocalDateGmt7(iso: string): string {
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return defaultSlotDate()
  const gmt7 = new Date(dt.getTime() + 7 * 3600 * 1000)
  return `${gmt7.getUTCFullYear()}-${String(gmt7.getUTCMonth() + 1).padStart(2, '0')}-${String(gmt7.getUTCDate()).padStart(2, '0')}`
}

function isGoogleMapsUrl(url: string): boolean {
  const trimmed = url.trim().toLowerCase()
  return (
    trimmed.startsWith('https://maps.app.goo.gl/') ||
    trimmed.startsWith('https://www.google.com/maps') ||
    trimmed.startsWith('https://maps.google.com/')
  )
}

function isTrustedOnlineMeetingUrl(url: string): boolean {
  const trimmed = url.trim().toLowerCase()
  return (
    trimmed.startsWith('https://meet.google.com/') ||
    trimmed.includes('zoom.us/') ||
    trimmed.includes('teams.microsoft.com/')
  )
}

function loadFavoriteIds(): string[] {
  try {
    const raw = localStorage.getItem(FAVORITES_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed.filter((x) => typeof x === 'string') : []
  } catch {
    return []
  }
}

function maskEmailForStorage(raw: string): string {
  const trimmed = raw.trim()
  const at = trimmed.indexOf('@')
  if (at <= 0) return 'Lấy từ kho PII sau khi cập nhật'
  const local = trimmed.slice(0, at)
  const domain = trimmed.slice(at)
  return `${local.slice(0, Math.min(2, local.length))}***${domain}`
}

export default function EmailDraftModal({
  open,
  onOpenChange,
  screeningId,
  maskedCode,
  candidateName,
  candidateEmail,
  positionTitle,
  onRevealContact,
  onSent,
}: EmailDraftModalProps) {
  const { user } = useAuth()
  const canApproveTeamTemplates = isHRManager(user?.role) || isAdmin(user?.role)
  const [tplRefreshKey, setTplRefreshKey] = useState(0)
  const [revealedInModal, setRevealedInModal] = useState<{ fullName: string; email: string } | null>(null)
  const [revealingContact, setRevealingContact] = useState(false)
  const effectiveCandidateName = revealedInModal?.fullName || candidateName
  const effectiveCandidateEmail = revealedInModal?.email || candidateEmail

  const locationInputRef = useRef<HTMLInputElement | null>(null)
  const bodyTextareaRef = useRef<HTMLTextAreaElement | null>(null)

  const initialLocal = getLocalInterviewDraft(screeningId)
  const [draft, setDraft] = useState<EmailDraft | null>(() =>
    initialLocal
      ? {
        id: initialLocal.id,
        candidateId: screeningId,
        screeningId,
        interviewId: `local-slot-${screeningId}`,
        sourceTemplateId: initialLocal.sourceTemplateId,
        sourceTemplateVersion: 1,
        latestTemplateVersion: 1,
        subjectTpl: initialLocal.subject,
        bodyTpl: initialLocal.bodyText,
        renderedSubject: initialLocal.subject,
        renderedBodyText: initialLocal.bodyText,
        renderedBodyHtml: initialLocal.bodyText,
        version: initialLocal.version,
        status: initialLocal.status,
        issues: [],
        canSend: true,
        hasUndo: false,
        maskedToEmail: initialLocal.maskedToEmail,
        candidateName: initialLocal.candidateName,
        formattedTimeRange: initialLocal.formattedTimeRange,
        formattedDeadline: null,
        ccEmails: initialLocal.ccEmails,
        overrideReason: initialLocal.overrideReason || null,
        slot: {
          id: `local-slot-${screeningId}`,
          screeningId,
          roundName: initialLocal.selectedRounds[0] ?? 'round1',
          startUtc: initialLocal.startUtc,
          endUtc: initialLocal.endUtc,
          tz: 'Asia/Ho_Chi_Minh',
          mode: initialLocal.mode,
          locationOrLink: initialLocal.locationOrLink,
          roomName: null,
          interviewerIds: [],
          interviewerNames: initialLocal.interviewers,
          icsUid: `local-${screeningId}`,
          icsSequence: 0,
          status: initialLocal.status === 'sent' ? 'invited' : 'scheduled',
        },
        lastSendError: initialLocal.lastSendError,
        sentAt: initialLocal.sentAt,
      }
      : null,
  )
  const [subjectInput, setSubjectInput] = useState(() => initialLocal?.subject ?? '')
  const [bodyInput, setBodyInput] = useState(() => initialLocal?.bodyText ?? '')
  const [ccInput, setCcInput] = useState(() => initialLocal?.ccEmails.join(', ') ?? '')
  const [overrideReason, setOverrideReason] = useState(() => initialLocal?.overrideReason ?? '')
  const [ackedCodes, setAckedCodes] = useState<string[]>([])
  const [dirty, setDirty] = useState(false)
  const [manualSubjectEdited, setManualSubjectEdited] = useState(false)
  const [manualBodyEdited, setManualBodyEdited] = useState(false)
  const [isEditingBody, setIsEditingBody] = useState(false)

  // Template strip & dialogs
  const [stripTab, setStripTab] = useState<'all' | 'fav'>('all')
  const [favoriteIds, setFavoriteIds] = useState<string[]>(() => loadFavoriteIds())
  const [templateDialogOpen, setTemplateDialogOpen] = useState(false)
  const [uploadDialogOpen, setUploadDialogOpen] = useState(false)
  const [reviewDialogOpen, setReviewDialogOpen] = useState(false)
  const [tplSearch, setTplSearch] = useState('')
  const [tplFilterMode, setTplFilterMode] = useState<string>('all')
  const [tplFilterLocale, setTplFilterLocale] = useState<string>('all')
  const [tplOnlyFav, setTplOnlyFav] = useState(false)
  const [selectedTemplate, setSelectedTemplate] = useState<EmailTemplate | null>(null)
  const [templatePreview, setTemplatePreview] = useState<EmailTemplatePreview | null>(null)
  const [pendingApplyMode, setPendingApplyMode] = useState<EmailTemplate | null>(null)

  // Sub-modals (Screens 9, 11, 12, 14)
  const [issuesDialogOpen, setIssuesDialogOpen] = useState(false)
  const [confirmSendOpen, setConfirmSendOpen] = useState(false)
  const [confirmChecked, setConfirmChecked] = useState(false)
  const [sentDetailOpen, setSentDetailOpen] = useState(false)
  const [fixAddressOpen, setFixAddressOpen] = useState(false)
  const [fixEmailValue, setFixEmailValue] = useState('')
  const [fixUpdateProfile, setFixUpdateProfile] = useState(false)
  const [lastRequestId, setLastRequestId] = useState<string | null>(null)

  // Left-panel interview session form state
  const [selectedRounds, setSelectedRounds] = useState<RoundKey[]>(() => initialLocal?.selectedRounds ?? ['round1'])
  const [roundTimes, setRoundTimes] = useState<Record<RoundKey, RoundTimeRange>>(
    () =>
      initialLocal?.roundTimes ?? {
        round1: { start: ROUND_META.round1.defaultStart, end: ROUND_META.round1.defaultEnd },
        round2: { start: ROUND_META.round2.defaultStart, end: ROUND_META.round2.defaultEnd },
        final: { start: ROUND_META.final.defaultStart, end: ROUND_META.final.defaultEnd },
      },
  )
  const [slotDate, setSlotDate] = useState(() => initialLocal?.slotDate ?? defaultSlotDate())
  const [slotMode, setSlotMode] = useState<'online' | 'offline'>(() => initialLocal?.mode ?? 'offline')
  const [slotLocation, setSlotLocation] = useState(() => initialLocal?.locationOrLink ?? '')
  const [googleMapsUrl, setGoogleMapsUrl] = useState(() => initialLocal?.googleMapsUrl ?? '')
  const [onlineLinkAcked, setOnlineLinkAcked] = useState(false)
  const [interviewers, setInterviewers] = useState<string[]>(
    () => initialLocal?.interviewers ?? ['Tech Lead', 'HR Manager'],
  )
  const [interviewerPopoverOpen, setInterviewerPopoverOpen] = useState(false)
  const [interviewerSearch, setInterviewerSearch] = useState('')
  const [customInterviewer, setCustomInterviewer] = useState('')
  const [slotFormError, setSlotFormError] = useState<ApiError | null>(null)

  function toggleFavorite(id: string) {
    setFavoriteIds((prev) => {
      const next = prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
      try {
        localStorage.setItem(FAVORITES_STORAGE_KEY, JSON.stringify(next))
      } catch {
        // ignore storage quota errors
      }
      return next
    })
  }

  function syncDraftState(next: EmailDraft) {
    setDraft(next)
    setSubjectInput(next.renderedSubject || next.subjectTpl)
    setBodyInput(next.bodyTpl)
    setCcInput(next.ccEmails.join(', '))
    setOverrideReason(next.overrideReason ?? '')
    setDirty(false)
    setManualSubjectEdited(false)
    setManualBodyEdited(false)

    const s = next.slot
    if (s) {
      const rKey: RoundKey = s.roundName === 'round2' || s.roundName === 'final' ? s.roundName : 'round1'
      setSelectedRounds((prev) => (prev.length > 1 ? prev : [rKey]))
      setSlotDate(isoToLocalDateGmt7(s.startUtc))
      setSlotMode(s.mode === 'online' ? 'online' : 'offline')
      setSlotLocation(s.locationOrLink || '')
      if (s.interviewerNames && s.interviewerNames.length > 0) {
        setInterviewers(s.interviewerNames)
      }
      setRoundTimes((prev) => ({
        ...prev,
        [rKey]: {
          start: isoToLocalHhmmGmt7(s.startUtc),
          end: isoToLocalHhmmGmt7(s.endUtc),
        },
      }))
    }
  }

  function buildDraftFromLocal(rec: LocalInterviewDraftRecord): EmailDraft {
    const firstRound = rec.selectedRounds[0] ?? 'round1'
    return {
      id: rec.id,
      candidateId: screeningId,
      screeningId,
      interviewId: `local-slot-${screeningId}`,
      sourceTemplateId: rec.sourceTemplateId,
      sourceTemplateVersion: 1,
      latestTemplateVersion: 1,
      subjectTpl: rec.subject,
      bodyTpl: rec.bodyText,
      renderedSubject: rec.subject,
      renderedBodyText: rec.bodyText,
      renderedBodyHtml: rec.bodyText,
      version: rec.version,
      status: rec.status,
      issues: [],
      canSend: true,
      hasUndo: false,
      maskedToEmail: rec.maskedToEmail,
      candidateName: rec.candidateName,
      formattedTimeRange: rec.formattedTimeRange,
      formattedDeadline: null,
      ccEmails: rec.ccEmails,
      overrideReason: rec.overrideReason || null,
      slot: {
        id: `local-slot-${screeningId}`,
        screeningId,
        roundName: firstRound,
        startUtc: rec.startUtc,
        endUtc: rec.endUtc,
        tz: 'Asia/Ho_Chi_Minh',
        mode: rec.mode,
        locationOrLink: rec.locationOrLink,
        roomName: null,
        interviewerIds: [],
        interviewerNames: rec.interviewers,
        icsUid: `local-${screeningId}`,
        icsSequence: 0,
        status: rec.status === 'sent' ? 'invited' : 'scheduled',
      },
      lastSendError: rec.lastSendError,
      sentAt: rec.sentAt,
    }
  }

  function persistLocalDraft(
    statusOverride?: LocalInterviewDraftRecord['status'],
    extra?: Partial<LocalInterviewDraftRecord>,
  ): EmailDraft {
    const ordered = ROUND_ORDER.filter((r) => selectedRounds.includes(r))
    const firstRound = ordered[0] ?? 'round1'
    const lastRound = ordered[ordered.length - 1] ?? firstRound
    const startUtc = `${slotDate}T${roundTimes[firstRound].start}:00+07:00`
    const endUtc = `${slotDate}T${roundTimes[lastRound].end}:00+07:00`
    const dateInfoCurr = formatDateVi(slotDate)
    const timeRange = `${dateInfoCurr.full} · ${ordered
      .map((rk) => `${ROUND_META[rk].label} ${roundTimes[rk].start}–${roundTimes[rk].end}`)
      .join(' · ')}`

    const subjectVal =
      draft || manualSubjectEdited ? subjectInput : `Thư mời phỏng vấn ${displayPosition} · ${dateInfoCurr.full}`
    const bodyVal =
      isEditingBody || manualBodyEdited ? bodyInput : buildLocalBodyText()
    const ccList = ccInput
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)

    const sanitizeForStorage = (text: string) =>
      effectiveCandidateName && effectiveCandidateName !== maskedCode
        ? text.split(effectiveCandidateName).join(maskedCode)
        : text

    const rec: LocalInterviewDraftRecord = {
      id: draft?.id || `local-draft-${screeningId}`,
      screeningId,
      status: statusOverride ?? draft?.status ?? 'draft',
      version: (draft?.version ?? 0) + 1,
      sourceTemplateId: draft?.sourceTemplateId ?? null,
      subject: sanitizeForStorage(subjectVal),
      bodyText: sanitizeForStorage(bodyVal),
      ccEmails: ccList,
      overrideReason: overrideReason.trim(),
      selectedRounds: ordered,
      roundTimes,
      slotDate,
      mode: slotMode,
      locationOrLink: slotLocation.trim(),
      googleMapsUrl: googleMapsUrl.trim(),
      interviewers: interviewers.map((s) => s.trim()).filter(Boolean),
      startUtc,
      endUtc,
      candidateName: maskedCode,
      maskedToEmail: effectiveCandidateEmail ? maskEmailForStorage(effectiveCandidateEmail) : 'Lấy từ kho PII sau khi cập nhật',
      formattedTimeRange: timeRange,
      sentAt: draft?.sentAt ?? null,
      lastSendError: draft?.lastSendError ?? null,
      updatedAt: new Date().toISOString(),
      ...extra,
    }
    saveLocalInterviewDraft(rec)
    const nextDraft = buildDraftFromLocal(rec)
    syncDraftState(nextDraft)
    onSent?.()
    return nextDraft
  }

  const createOrUpdateDraftMutation = useMutation({
    mutationFn: async () => {
      const ordered = ROUND_ORDER.filter((r) => selectedRounds.includes(r))
      if (ordered.length === 0) {
        throw {
          isApiError: true,
          status: 422,
          code: 'ROUND_REQUIRED',
          message: 'Vui lòng chọn ít nhất một vòng phỏng vấn.',
          field: 'roundName',
        }
      }
      if (!slotLocation.trim()) {
        throw {
          isApiError: true,
          status: 422,
          code: 'LOCATION_REQUIRED',
          message:
            slotMode === 'online'
              ? 'Chưa nhập link họp. Nút Gửi bị khoá.'
              : 'Chưa nhập địa điểm. Nút Gửi bị khoá.',
          field: 'locationOrLink',
        }
      }
      const cleanInterviewers = interviewers.map((s) => s.trim()).filter(Boolean)
      if (cleanInterviewers.length === 0) {
        throw {
          isApiError: true,
          status: 422,
          code: 'INTERVIEWER_REQUIRED',
          message: 'Vui lòng thêm ít nhất một người phỏng vấn.',
          field: 'interviewerNames',
        }
      }
      return persistLocalDraft('draft')
    },
    onSuccess: () => {
      setSlotFormError(null)
      toast.success('Đã tạo lịch & lưu bản nháp (không ghi vào DB).')
    },
    onError: (err) => {
      const normalized = normalizeError(err)
      setSlotFormError(normalized)
      setLastRequestId(normalized.requestId ?? null)
      toast.error(normalized.message)
    },
  })

  const saveDraftMutation = useMutation({
    mutationFn: async () => persistLocalDraft('draft'),
    onSuccess: () => {
      setIsEditingBody(false)
      toast.success('Đã lưu bản nháp.')
    },
    onError: (err) => {
      const normalized = normalizeError(err)
      setLastRequestId(normalized.requestId ?? null)
      toast.error(normalized.message)
    },
  })

  const previewSendMutation = useMutation({
    mutationFn: async () => {
      const current = draft ?? persistLocalDraft('draft')
      return sendStatelessEmailDraft({
        screeningId,
        roundName: (current.slot.roundName as RoundKey) || 'round1',
        startUtc: current.slot.startUtc,
        endUtc: current.slot.endUtc,
        tz: 'Asia/Ho_Chi_Minh',
        mode: current.slot.mode,
        locationOrLink: current.slot.locationOrLink,
        interviewerNames: current.slot.interviewerNames,
        subject: hydrateWithContact(current.renderedSubject),
        bodyText: hydrateWithContact(current.renderedBodyText),
        ccEmails: current.ccEmails,
        toEmail: effectiveCandidateEmail || current.maskedToEmail,
        positionTitle: displayPosition,
        testToSelf: true,
      })
    },
    onSuccess: () => toast.success('Đã gửi email thử tới địa chỉ HR của bạn.'),
    onError: (err) => toast.error(getErrorMessage(err, 'Không gửi thử được email.')),
  })

  const sendMutation = useMutation({
    mutationFn: async () => {
      let recipientEmail = effectiveCandidateEmail
      let recipientName = effectiveCandidateName
      if (!recipientEmail && onRevealContact) {
        const contact = await onRevealContact()
        setRevealedInModal(contact)
        recipientEmail = contact.email
        recipientName = contact.fullName
      }
      const current = draft ?? persistLocalDraft('draft')
      const injectName = (text: string) =>
        recipientName && recipientName !== maskedCode ? text.split(maskedCode).join(recipientName) : text
      return sendStatelessEmailDraft({
        screeningId,
        roundName: (current.slot.roundName as RoundKey) || 'round1',
        startUtc: current.slot.startUtc,
        endUtc: current.slot.endUtc,
        tz: 'Asia/Ho_Chi_Minh',
        mode: current.slot.mode,
        locationOrLink: current.slot.locationOrLink,
        interviewerNames: current.slot.interviewerNames,
        subject: injectName(current.renderedSubject),
        bodyText: injectName(current.renderedBodyText),
        ccEmails: current.ccEmails,
        toEmail: recipientEmail || current.maskedToEmail,
        positionTitle: displayPosition,
        testToSelf: false,
      })
    },
    onSuccess: (res) => {
      setConfirmSendOpen(false)
      setConfirmChecked(false)
      if (res.status === 'sent') {
        toast.success('Đã gửi email mời phỏng vấn thành công.')
        persistLocalDraft('sent', { sentAt: res.sentAt ?? new Date().toISOString(), lastSendError: null })
      } else {
        toast.error(res.error || 'Gửi email thất bại.')
        persistLocalDraft('failed', { lastSendError: res.error ?? 'Gửi email thất bại.' })
      }
    },
    onError: (err) => {
      setConfirmSendOpen(false)
      const normalized = normalizeError(err)
      setLastRequestId(normalized.requestId ?? null)
      toast.error(normalized.message)
    },
  })

  const fixEmailAndRetryMutation = useMutation({
    mutationFn: async () => {
      const current = draft ?? persistLocalDraft('draft')
      const res = await sendStatelessEmailDraft({
        screeningId,
        roundName: (current.slot.roundName as RoundKey) || 'round1',
        startUtc: current.slot.startUtc,
        endUtc: current.slot.endUtc,
        tz: 'Asia/Ho_Chi_Minh',
        mode: current.slot.mode,
        locationOrLink: current.slot.locationOrLink,
        interviewerNames: current.slot.interviewerNames,
        subject: hydrateWithContact(current.renderedSubject),
        bodyText: hydrateWithContact(current.renderedBodyText),
        ccEmails: current.ccEmails,
        toEmail: effectiveCandidateEmail || current.maskedToEmail,
        positionTitle: displayPosition,
        overrideCandidateEmail: fixEmailValue.trim(),
        testToSelf: false,
      })
      return res
    },
    onSuccess: (sentRes) => {
      setFixAddressOpen(false)
      if (sentRes.status === 'sent') {
        toast.success('Đã cập nhật địa chỉ và gửi email thành công.')
        persistLocalDraft('sent', {
          maskedToEmail: fixEmailValue.trim(),
          sentAt: sentRes.sentAt ?? new Date().toISOString(),
          lastSendError: null,
        })
      } else {
        persistLocalDraft('failed', { lastSendError: sentRes.error ?? 'Gửi lại thất bại.' })
        toast.error(sentRes.error || 'Gửi lại thất bại.')
      }
    },
    onError: (err) => {
      const normalized = normalizeError(err)
      setLastRequestId(normalized.requestId ?? null)
      toast.error(normalized.message)
    },
  })

  function renderTemplateText(tplStr: string): string {
    const ordered = ROUND_ORDER.filter((r) => selectedRounds.includes(r))
    const dInfo = formatDateVi(slotDate)
    const roundLabel = ordered.map((rk) => ROUND_META[rk].label).join(' + ')
    const timeRange = ordered
      .map((rk) => `${ROUND_META[rk].label} ${roundTimes[rk].start}–${roundTimes[rk].end}`)
      .join(' · ')
    const vars: Record<string, string> = {
      '{{company.name}}': 'ScreeningAI',
      '{{company.website}}': 'https://screeningai.vn',
      '{{position.title}}': displayPosition,
      '{{candidate.salutation}}': 'Anh/Chị',
      '{{candidate.name}}': displayCandidateName,
      '{{interview.round}}': roundLabel,
      '{{interview.date}}': dInfo.full,
      '{{interview.weekday_date}}': dInfo.full,
      '{{interview.time_range}}': `${dInfo.full} (${timeRange})`,
      '{{interview.duration}}': `${ordered.reduce((sum, rk) => sum + diffMinutes(roundTimes[rk].start, roundTimes[rk].end), 0)} phút`,
      '{{interview.mode}}': slotMode === 'online' ? 'Phỏng vấn trực tuyến (Online)' : 'Trực tiếp tại văn phòng',
      '{{interview.link}}': slotLocation.trim() || '[Chưa nhập link họp]',
      '{{interview.location}}': slotLocation.trim() || '[Chưa nhập địa điểm]',
      '{{interview.interviewers}}': interviewers.join(', ') || 'Hội đồng phỏng vấn',
      '{{interview.early_note}}':
        slotMode === 'online' ? 'Vui lòng vào phòng họp sớm 5 phút.' : 'Vui lòng có mặt sớm 10 phút.',
      '{{interview.deadline}}': dInfo.full,
      '{{hr.name}}': user?.fullName || 'Phòng Nhân sự',
      '{{hr.title}}': ROLE_LABELS[user?.role ?? ''] || 'HR Manager',
      '{{hr.contact}}': user?.email || 'hr@company.com',
      '{{hr.email}}': user?.email || 'hr@company.com',
      '{{hr.phone}}': '',
    }
    let out = tplStr
    if (slotMode === 'online') {
      out = out.replace(/Địa điểm:\s*\{\{interview\.location\}\}/g, 'Link phòng họp online: {{interview.link}}')
    }
    for (const [k, v] of Object.entries(vars)) {
      out = out.split(k).join(v)
    }
    return out
  }

  const applyTplMutation = useMutation({
    mutationFn: async ({ templateId, mode }: { templateId: string; mode: 'replace_all' | 'subject_only' }) => {
      const tpl = allTemplates.find((t) => t.id === templateId)
      if (!tpl) throw new Error('Không tìm thấy mẫu.')
      const nextSubj = renderTemplateText(tpl.subjectTpl)
      const nextBody = mode === 'subject_only' ? bodyInput : renderTemplateText(tpl.bodyTpl)
      setSubjectInput(nextSubj)
      setManualSubjectEdited(true)
      if (mode === 'replace_all') {
        setBodyInput(nextBody)
        setManualBodyEdited(true)
      }
      return persistLocalDraft('draft', {
        sourceTemplateId: tpl.id,
        subject: nextSubj,
        bodyText: nextBody,
      })
    },
    onSuccess: () => {
      setTemplateDialogOpen(false)
      setPendingApplyMode(null)
      toast.success('Đã áp dụng mail mẫu vào bản nháp.')
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Không thể áp dụng mail mẫu.')),
  })

  function handleOpenChange(nextOpen: boolean) {
    if (!nextOpen) {
      setDraft(null)
      setAckedCodes([])
      setDirty(false)
      setManualSubjectEdited(false)
      setManualBodyEdited(false)
      setIsEditingBody(false)
      setSlotFormError(null)
      setConfirmSendOpen(false)
      setConfirmChecked(false)
      setTemplateDialogOpen(false)
      setIssuesDialogOpen(false)
      setSentDetailOpen(false)
      setFixAddressOpen(false)
    }
    onOpenChange(nextOpen)
  }

  function toggleRound(rk: RoundKey) {
    setSlotFormError(null)
    setSelectedRounds((prev) => {
      if (prev.includes(rk)) {
        if (prev.length === 1) return prev
        return prev.filter((r) => r !== rk)
      }
      return ROUND_ORDER.filter((r) => prev.includes(r) || r === rk)
    })
  }

  function handleRoundStartChange(rk: RoundKey, nextStart: string) {
    const autoEnd = addMinutesToTime(nextStart, ROUND_META[rk].durationMins)
    setRoundTimes((prev) => ({
      ...prev,
      [rk]: { start: nextStart, end: autoEnd },
    }))
    if (slotFormError) setSlotFormError(null)
  }

  function handleModeChange(nextMode: 'online' | 'offline') {
    if (nextMode === slotMode) return
    setSlotMode(nextMode)
    setSlotLocation('')
    setGoogleMapsUrl('')
    setOnlineLinkAcked(false)
    if (slotFormError) setSlotFormError(null)
  }

  function toggleInterviewerOption(label: string) {
    setInterviewers((prev) => (prev.includes(label) ? prev.filter((x) => x !== label) : [...prev, label]))
    if (slotFormError) setSlotFormError(null)
  }

  function addCustomInterviewer() {
    const cleaned = customInterviewer.trim()
    if (!cleaned) return
    if (!interviewers.includes(cleaned)) {
      setInterviewers((prev) => [...prev, cleaned])
    }
    setCustomInterviewer('')
    if (slotFormError) setSlotFormError(null)
  }

  function handleSelectPreviewTemplate(tpl: EmailTemplate) {
    setSelectedTemplate(tpl)
    setTemplatePreview({
      templateId: tpl.id,
      subject: renderTemplateText(tpl.subjectTpl),
      bodyText: renderTemplateText(tpl.bodyTpl),
      bodyHtml: '',
      issues: [],
    })
  }

  function handleQuickSelectTemplate(tpl: EmailTemplate) {
    if (dirty) {
      setPendingApplyMode(tpl)
      return
    }
    applyTplMutation.mutate({ templateId: tpl.id, mode: 'replace_all' })
  }

  function wrapBodySelection(prefix: string, suffix: string) {
    setIsEditingBody(true)
    setDirty(true)
    const ta = bodyTextareaRef.current
    if (!ta) {
      setBodyInput((prev) => `${prev}${prefix}nội dung${suffix}`)
      return
    }
    const start = ta.selectionStart ?? bodyInput.length
    const end = ta.selectionEnd ?? bodyInput.length
    const selected = bodyInput.slice(start, end) || 'nội dung'
    setBodyInput(bodyInput.slice(0, start) + prefix + selected + suffix + bodyInput.slice(end))
  }

  const orderedSelected = ROUND_ORDER.filter((r) => selectedRounds.includes(r))
  const dateInfo = formatDateVi(slotDate)
  const displayCandidateName = effectiveCandidateName || maskedCode
  const displayToEmail = effectiveCandidateEmail || draft?.maskedToEmail || 'Chưa mở thông tin liên hệ'
  const displayPosition = positionTitle || 'vị trí ứng tuyển'

  function hydrateWithContact(text: string): string {
    let resolved = text
    if (effectiveCandidateName && effectiveCandidateName !== maskedCode) {
      resolved = resolved.split(maskedCode).join(effectiveCandidateName)
    }
    if (positionTitle && positionTitle !== 'vị trí ứng tuyển') {
      resolved = resolved.split('vị trí ứng tuyển').join(positionTitle)
    }
    return resolved
  }

  async function handleRevealInModal() {
    if (!onRevealContact || revealingContact) return
    setRevealingContact(true)
    try {
      const contact = await onRevealContact()
      setRevealedInModal(contact)
      if (bodyInput.includes(maskedCode) && contact.fullName) {
        setBodyInput((prev) => prev.split(maskedCode).join(contact.fullName))
      }
      toast.success('Đã mở và điền tên, email ứng viên.')
    } catch (err) {
      toast.error(getErrorMessage(err, 'Không mở được thông tin liên hệ ứng viên.'))
    } finally {
      setRevealingContact(false)
    }
  }

  // Templates & favorites (purely local built-ins + uploaded localStorage templates, zero DB)
  const localTpls = tplRefreshKey >= 0 ? getLocalUploadedTemplates() : []
  const seenTplIds = new Set(BUILTIN_EMAIL_TEMPLATES.map((t) => t.id))
  const allTemplates = [...localTpls.filter((t) => !seenTplIds.has(t.id)), ...BUILTIN_EMAIL_TEMPLATES]

  const effectiveFavIds = new Set(favoriteIds)
  if (favoriteIds.length === 0) {
    for (const t of allTemplates) {
      if (t.recommended) effectiveFavIds.add(t.id)
    }
  }

  const stripTemplates = stripTab === 'fav' ? allTemplates.filter((t) => effectiveFavIds.has(t.id)) : allTemplates

  const modalTemplates = allTemplates.filter((t) => {
    if (tplFilterMode !== 'all' && t.mode !== tplFilterMode) return false
    if (tplFilterLocale !== 'all' && t.locale !== tplFilterLocale) return false
    if (tplOnlyFav && !effectiveFavIds.has(t.id)) return false
    if (tplSearch.trim() && !t.name.toLowerCase().includes(tplSearch.trim().toLowerCase())) return false
    return true
  })

  const activeTemplateName = !draft?.sourceTemplateId
    ? 'Mẫu 1 – Dành cho mọi vị trí'
    : (allTemplates.find((t) => t.id === draft.sourceTemplateId)?.name ?? 'Tuỳ chỉnh')

  // Client + server issues combined for Screen 3 & 11
  const locationMissing = !slotLocation.trim()
  const untrustedOnlineLink =
    slotMode === 'online' && Boolean(slotLocation.trim()) && !isTrustedOnlineMeetingUrl(slotLocation)
  const invalidMapsLink =
    slotMode === 'offline' && Boolean(googleMapsUrl.trim()) && !isGoogleMapsUrl(googleMapsUrl)

  const serverErrors = (draft?.issues ?? []).filter((i) => i.level === 'ERROR')
  const serverWarnings = (draft?.issues ?? []).filter((i) => i.level === 'WARNING')
  const serverInfos = (draft?.issues ?? []).filter((i) => i.level === 'INFO')

  const totalErrorCount = serverErrors.length + (locationMissing ? 1 : 0)
  const totalWarningCount =
    serverWarnings.length + (untrustedOnlineLink ? 1 : 0) + (invalidMapsLink ? 1 : 0)

  const requiredAcks = serverWarnings.filter((w) => w.requiresAck).map((w) => w.code)
  const allWarningsAcked =
    requiredAcks.every((code) => ackedCodes.includes(code)) && (!untrustedOnlineLink || onlineLinkAcked)

  const isReadOnly = draft?.status === 'sent' || draft?.status === 'sending' || draft?.status === 'unknown'
  const canClickSend = Boolean(
    draft && !dirty && totalErrorCount === 0 && allWarningsAcked && !isReadOnly,
  )

  const fixEmailTrimmed = fixEmailValue.trim()
  const fixEmailValid = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(fixEmailTrimmed)

  const localPreviewSubject = draft
    ? draft.renderedSubject
    : 'Thư mời phỏng vấn – ScreeningAI'

  function buildLocalBodyText(): string {
    const locVal = slotLocation.trim() || '[chưa có địa điểm]'
    const mapsLine = slotMode === 'offline' && googleMapsUrl.trim() ? ` (Bản đồ: ${googleMapsUrl.trim()})` : ''
    const roundLine = orderedSelected
      .map((rk) => `${ROUND_META[rk].label} ${roundTimes[rk].start}–${roundTimes[rk].end}`)
      .join(' · ')
    return [
      `Kính gửi ${displayCandidateName},`,
      '',
      `Cảm ơn bạn đã quan tâm và ứng tuyển vào vị trí ${displayPosition} tại ScreeningAI. Sau khi xem xét hồ sơ, chúng tôi nhận thấy bạn phù hợp với yêu cầu tuyển dụng và mong muốn mời bạn tham gia buổi phỏng vấn để trao đổi chi tiết hơn về công việc.`,
      '',
      `• Thời gian: ${dateInfo.full} (${roundLine})`,
      `• ${slotMode === 'online' ? 'Link phòng họp online' : 'Địa điểm'}: ${locVal}${mapsLine}`,
      `• Người liên hệ: ${user?.fullName || 'Phòng Nhân sự'} · ${user?.email || 'hr@company.com'}`,
      '',
      `Vui lòng xác nhận sự tham gia của bạn bằng cách phản hồi email này trước ${dateInfo.full}. Nếu bạn có bất kỳ câu hỏi nào, đừng ngần ngại liên hệ với chúng tôi qua thông tin trên.`,
      '',
      'Rất mong được gặp bạn trong buổi phỏng vấn!',
      '',
      `Trân trọng,\n${user?.fullName || 'Phòng Nhân sự'}\n${ROLE_LABELS[user?.role ?? ''] || 'HR Manager'} · ScreeningAI\n${user?.email || 'hr@company.com'}`,
    ].join('\n')
  }

  function enterManualBodyEdit() {
    if (isReadOnly) return
    if (!draft && !manualBodyEdited) {
      setBodyInput(buildLocalBodyText())
    }
    setIsEditingBody(true)
  }

  return (
    <>
      <Dialog open={open} onOpenChange={handleOpenChange}>
        <DialogContent className="flex h-[94dvh] max-h-[900px] max-w-[96vw] flex-col gap-0 overflow-hidden p-0 sm:max-w-[1280px]">
          {/* Header (Screen 3) */}
          <DialogHeader className="shrink-0 border-b px-6 py-3.5">
            <div className="flex flex-wrap items-center justify-between gap-3 pr-8">
              <div>
                <DialogTitle className="text-lg font-bold text-foreground">
                  Soạn email mời phỏng vấn
                </DialogTitle>
                <DialogDescription className="mt-0.5 text-xs text-muted-foreground">
                  {displayCandidateName} · {displayPosition} · {displayToEmail}
                </DialogDescription>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {(totalErrorCount > 0 || totalWarningCount > 0) && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => setIssuesDialogOpen(true)}
                    className={cn(
                      'h-8 rounded-lg px-3 text-xs font-semibold',
                      totalErrorCount > 0
                        ? 'border-[#F1B8B8] bg-[#FDE8E8] text-[#9B1C1C] hover:bg-[#FDE8E8]/80'
                        : 'border-[#EBCB8B] bg-[#FFF3DC] text-[#6B4200] hover:bg-[#FFF3DC]/80',
                    )}
                  >
                    {totalErrorCount} lỗi · {totalWarningCount} cảnh báo
                  </Button>
                )}
                <span
                  className={cn(
                    'rounded-full px-3 py-1 text-xs font-medium',
                    draft?.status === 'sent'
                      ? 'bg-[#E3F4EC] text-[#0B5E44]'
                      : draft?.status === 'failed'
                        ? 'bg-[#FDE8E8] text-[#9B1C1C]'
                        : 'bg-[#FFF3DC] text-[#6B4200]',
                  )}
                >
                  {draft?.status === 'sent'
                    ? `Đã gửi · ${draft.formattedTimeRange}`
                    : draft?.status === 'sending'
                      ? 'Đang gửi...'
                      : draft?.status === 'failed'
                        ? 'Gửi thất bại'
                        : `Bản nháp · chưa gửi · ${dateInfo.full}`}
                </span>
              </div>
            </div>
          </DialogHeader>

          {!effectiveCandidateEmail && onRevealContact && !isReadOnly && (
            <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b bg-amber-500/10 px-6 py-2 text-xs">
              <span className="text-amber-800 dark:text-amber-300">
                Đang hiển thị mã ẩn danh <strong>{maskedCode}</strong>. Mở thông tin liên hệ để tự động điền tên thật và email nhận thư (có ghi nhận bảo mật PII).
              </span>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="h-7 text-xs"
                disabled={revealingContact}
                onClick={() => { void handleRevealInModal() }}
              >
                <Unlock className="mr-1.5 size-3.5" />
                {revealingContact ? 'Đang mở…' : 'Mở tên & email ứng viên'}
              </Button>
            </div>
          )}

          {/* Template Strip Bar (Screen 3) */}
          <div className="flex shrink-0 flex-wrap items-center gap-2.5 border-b bg-[#FBFCFB] px-6 py-2.5 dark:bg-muted/10">
            <span className="text-xs font-bold text-foreground">Mẫu email</span>
            <div className="flex rounded-lg bg-[#E6ECE9] p-0.5 dark:bg-muted">
              <button
                type="button"
                onClick={() => setStripTab('all')}
                className={cn(
                  'rounded-md px-2.5 py-1 text-xs font-semibold transition',
                  stripTab === 'all' ? 'bg-background text-foreground shadow-xs' : 'text-muted-foreground',
                )}
              >
                Tất cả ({allTemplates.length})
              </button>
              <button
                type="button"
                onClick={() => setStripTab('fav')}
                className={cn(
                  'rounded-md px-2.5 py-1 text-xs font-semibold transition',
                  stripTab === 'fav' ? 'bg-background text-foreground shadow-xs' : 'text-muted-foreground',
                )}
              >
                ★ Yêu thích ({allTemplates.filter((t) => effectiveFavIds.has(t.id)).length})
              </button>
            </div>

            <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto py-0.5">
              {stripTemplates.slice(0, 6).map((tpl) => {
                const isActive = draft?.sourceTemplateId === tpl.id
                const isFav = effectiveFavIds.has(tpl.id)
                return (
                  <button
                    key={tpl.id}
                    type="button"
                    disabled={isReadOnly || applyTplMutation.isPending}
                    onClick={() => handleQuickSelectTemplate(tpl)}
                    className={cn(
                      'inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium whitespace-nowrap transition',
                      isActive
                        ? 'border-2 border-[#0E7C5A] bg-[#E3F4EC] font-bold text-[#0B5E44]'
                        : 'border-input bg-background text-foreground hover:bg-muted/40',
                    )}
                  >
                    {isFav && <span className="text-[#B9812A]">★</span>}
                    <span>{tpl.name}</span>
                  </button>
                )
              })}
            </div>

            <div className="flex shrink-0 items-center gap-1.5">
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-8 text-xs"
                onClick={() => setTemplateDialogOpen(true)}
              >
                Xem tất cả mẫu
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-8 border-[#0E7C5A] text-xs text-[#0B5E44]"
                onClick={() => setUploadDialogOpen(true)}
              >
                <FileUp className="mr-1 size-3.5" /> Tải mẫu lên
              </Button>
              {canApproveTeamTemplates && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-8 text-xs text-[#0B5E44]"
                  onClick={() => setReviewDialogOpen(true)}
                >
                  <ShieldCheck className="mr-1 size-3.5" /> Duyệt mẫu
                </Button>
              )}
            </div>
          </div>

          <div className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto lg:grid-cols-[470px_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)] lg:overflow-hidden">
            {/* Left Column: 1 · THÔNG TIN BUỔI PHỎNG VẤN */}
            <div className="min-h-0 border-b lg:h-full lg:overflow-y-auto lg:border-r lg:border-b-0">
              <div className="flex flex-col gap-3.5 p-6">
                <div className="text-xs font-bold tracking-wider text-[#0B5E44] dark:text-emerald-400">
                  1 · THÔNG TIN BUỔI PHỎNG VẤN
                </div>

                {slotFormError && (
                  <Alert variant="destructive">
                    <XCircle className="size-4" />
                    <AlertTitle className="text-sm">
                      {slotFormError.status >= 500 ? 'Lỗi hệ thống' : 'Không thể tạo lịch phỏng vấn'}
                    </AlertTitle>
                    <AlertDescription className="text-xs">
                      <p>{slotFormError.message}</p>
                      {slotFormError.requestId && (
                        <p className="mt-1 font-mono text-[11px] opacity-90">
                          Mã tham chiếu: {slotFormError.requestId}
                        </p>
                      )}
                    </AlertDescription>
                  </Alert>
                )}

                {/* Vòng mời */}
                <div className="space-y-1.5">
                  <Label className="text-xs font-semibold">Vòng mời</Label>
                  <div className="flex flex-wrap gap-2">
                    {ROUND_ORDER.map((rk) => {
                      const checked = selectedRounds.includes(rk)
                      return (
                        <label
                          key={rk}
                          className={cn(
                            'flex h-9 cursor-pointer items-center gap-2 rounded-[10px] border px-3 text-xs font-semibold transition-colors',
                            checked
                              ? 'border-[#0E7C5A] bg-[#E3F4EC] text-[#0B5E44] dark:bg-emerald-950/50 dark:text-emerald-300'
                              : 'border-input bg-background text-foreground hover:bg-muted/40',
                          )}
                        >
                          <Checkbox checked={checked} disabled={isReadOnly} onCheckedChange={() => toggleRound(rk)} />
                          <span>{ROUND_META[rk].label}</span>
                        </label>
                      )
                    })}
                  </div>
                </div>

                {/* Ngày + Hình thức */}
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="slot-date" className="text-xs font-semibold">
                      Ngày (GMT+7)
                    </Label>
                    <Input
                      id="slot-date"
                      type="date"
                      value={slotDate}
                      disabled={isReadOnly}
                      onChange={(e) => {
                        setSlotDate(e.target.value)
                        if (slotFormError) setSlotFormError(null)
                      }}
                      className="h-10 rounded-[10px] text-sm"
                    />
                    <p className="text-[11px] text-muted-foreground">
                      {dateInfo.weekday} ·{' '}
                      {dateInfo.daysRemaining >= 0
                        ? `còn ${dateInfo.daysRemaining} ngày`
                        : 'ngày trong quá khứ'}
                    </p>
                  </div>

                  <div className="space-y-1">
                    <Label className="text-xs font-semibold">Hình thức</Label>
                    <Select
                      value={slotMode}
                      disabled={isReadOnly}
                      onValueChange={(v) => handleModeChange(v as 'online' | 'offline')}
                    >
                      <SelectTrigger className="h-10 rounded-[10px] text-sm">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="offline">Trực tiếp tại văn phòng</SelectItem>
                        <SelectItem value="online">Online (Meet/Zoom/Teams)</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                {/* Địa điểm / Link họp (Screen 3 & Screen 6) */}
                <div className="space-y-1">
                  <Label htmlFor="slot-location" className="text-xs font-semibold">
                    {slotMode === 'online' ? 'Link họp (bắt buộc)' : 'Địa điểm (bắt buộc)'}
                  </Label>
                  <Input
                    ref={locationInputRef}
                    id="slot-location"
                    value={slotLocation}
                    disabled={isReadOnly}
                    onChange={(e) => {
                      setSlotLocation(e.target.value)
                      setOnlineLinkAcked(false)
                      if (slotFormError) setSlotFormError(null)
                    }}
                    placeholder={
                      slotMode === 'online' ? 'https://meet.google.com/...' : 'Nhập địa chỉ, tầng, phòng'
                    }
                    className={cn(
                      'h-10 rounded-[10px] text-sm',
                      locationMissing && 'border-[#C0392B]',
                      untrustedOnlineLink && 'border-[#B9812A]',
                    )}
                  />
                  {locationMissing && (
                    <p className="text-[11px] font-medium text-[#9B1C1C]">
                      {slotMode === 'online'
                        ? 'Chưa nhập link họp. Nút Gửi bị khoá.'
                        : 'Chưa nhập địa điểm. Nút Gửi bị khoá.'}
                    </p>
                  )}
                  {slotFormError?.fieldErrors?.locationOrLink && (
                    <p className="text-[11px] text-destructive">{slotFormError.fieldErrors.locationOrLink}</p>
                  )}
                </div>

                {slotMode === 'offline' ? (
                  <div className="space-y-1">
                    <Label htmlFor="slot-maps" className="text-xs font-semibold">
                      Link Google Maps (không bắt buộc)
                    </Label>
                    <div className="flex gap-2">
                      <Input
                        id="slot-maps"
                        value={googleMapsUrl}
                        disabled={isReadOnly}
                        onChange={(e) => setGoogleMapsUrl(e.target.value)}
                        placeholder="https://maps.app.goo.gl/..."
                        className="h-10 rounded-[10px] text-sm"
                      />
                      <Button
                        type="button"
                        variant="outline"
                        disabled={!googleMapsUrl.trim()}
                        className="h-10 shrink-0 rounded-[10px] text-xs"
                        onClick={() => window.open(googleMapsUrl, '_blank', 'noopener,noreferrer')}
                      >
                        <ExternalLink className="mr-1 size-3.5" /> Xem thử
                      </Button>
                    </div>
                    {googleMapsUrl.trim() && (
                      <p
                        className={cn(
                          'text-[11px]',
                          isGoogleMapsUrl(googleMapsUrl) ? 'text-[#0B5E44]' : 'text-[#6B4200]',
                        )}
                      >
                        {isGoogleMapsUrl(googleMapsUrl)
                          ? 'Link Google Maps hợp lệ. Ứng viên bấm vào để mở bản đồ.'
                          : 'Link không thuộc Google Maps; hãy kiểm tra kỹ trước khi gửi.'}
                      </p>
                    )}
                  </div>
                ) : (
                  <>
                    {untrustedOnlineLink && (
                      <div className="space-y-1.5 rounded-[10px] border border-[#EBCB8B] bg-[#FFF3DC] p-2.5 text-xs text-[#6B4200]">
                        <div>Link không thuộc Meet, Zoom, Teams. Kiểm tra lại trước khi gửi.</div>
                        <label className="flex items-center gap-2 font-medium">
                          <Checkbox
                            checked={onlineLinkAcked}
                            onCheckedChange={(c) => setOnlineLinkAcked(Boolean(c))}
                          />
                          Tôi đã xem
                        </label>
                      </div>
                    )}
                    <div className="rounded-[10px] border border-[#DDE5E1] bg-[#EEF3F1] p-2.5 text-xs text-foreground">
                      Online: nhắc ứng viên vào link sớm 5 phút. Đổi từ Trực tiếp sang Online sẽ xoá giá trị Địa điểm cũ.
                    </div>
                  </>
                )}

                {/* Người phỏng vấn (Screen 5) */}
                <div className="space-y-1.5">
                  <Label className="text-xs font-semibold">Người phỏng vấn</Label>
                  <div className="flex min-h-10 flex-wrap items-center gap-1.5 rounded-[10px] border border-input bg-background px-2.5 py-1.5">
                    {interviewers.map((person) => (
                      <span
                        key={person}
                        className="inline-flex items-center gap-1 rounded-full bg-[#E3F4EC] py-0.5 pr-1.5 pl-2.5 text-xs font-medium text-[#0B5E44] dark:bg-emerald-950/60 dark:text-emerald-300"
                      >
                        {person}
                        {!isReadOnly && (
                          <button
                            type="button"
                            aria-label={`Xoá ${person}`}
                            onClick={() => setInterviewers((prev) => prev.filter((p) => p !== person))}
                            className="rounded-full bg-background p-0.5 text-foreground hover:bg-muted"
                          >
                            <X className="size-3" />
                          </button>
                        )}
                      </span>
                    ))}
                    {!isReadOnly && (
                      <Popover open={interviewerPopoverOpen} onOpenChange={setInterviewerPopoverOpen}>
                        <PopoverTrigger asChild>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="h-7 rounded-lg border-[#0E7C5A] px-2.5 text-xs text-[#0B5E44]"
                          >
                            + Thêm người
                          </Button>
                        </PopoverTrigger>
                        <PopoverContent align="start" className="w-80 p-3">
                          <div className="space-y-2.5">
                            <Input
                              value={interviewerSearch}
                              onChange={(e) => setInterviewerSearch(e.target.value)}
                              placeholder="Tìm theo tên hoặc chức danh"
                              className="h-8 text-xs"
                            />
                            <div className="max-h-44 space-y-1 overflow-y-auto">
                              {DEFAULT_INTERVIEWER_OPTIONS
                                .filter((u) => {
                                  const q = interviewerSearch.trim().toLowerCase()
                                  if (!q) return true
                                  return (
                                    u.fullName.toLowerCase().includes(q) ||
                                    u.role.toLowerCase().includes(q)
                                  )
                                })
                                .map((u) => {
                                  const label = `${u.fullName} · ${ROLE_LABELS[u.role] ?? u.role}`
                                  const checked = interviewers.includes(label)
                                  return (
                                    <label
                                      key={u.id}
                                      className="flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1.5 text-xs hover:bg-muted/50"
                                    >
                                      <Checkbox
                                        checked={checked}
                                        onCheckedChange={() => toggleInterviewerOption(label)}
                                      />
                                      <span className="flex-1 truncate">{label}</span>
                                      {checked && <span className="text-[11px] text-muted-foreground">(đã thêm)</span>}
                                    </label>
                                  )
                                })}
                            </div>
                            <div className="flex gap-1.5 border-t pt-2">
                              <Input
                                value={customInterviewer}
                                onChange={(e) => setCustomInterviewer(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') {
                                    e.preventDefault()
                                    addCustomInterviewer()
                                  }
                                }}
                                placeholder="Hoặc thêm người ngoài danh sách..."
                                className="h-8 text-xs"
                              />
                              <Button type="button" size="sm" className="h-8 text-xs" onClick={addCustomInterviewer}>
                                Thêm
                              </Button>
                            </div>
                            <p className="text-[11px] text-muted-foreground">
                              Chọn từ danh sách nhân sự. Người được thêm sẽ hiện trong email và có thể được CC.
                            </p>
                          </div>
                        </PopoverContent>
                      </Popover>
                    )}
                  </div>
                </div>

                {/* KHUNG GIỜ TỪNG VÒNG */}
                <div className="space-y-2 pt-1">
                  <div className="text-xs font-bold tracking-wider text-[#0B5E44] dark:text-emerald-400">
                    KHUNG GIỜ TỪNG VÒNG (giờ kết thúc tự tính)
                  </div>
                  {orderedSelected.map((rk) => {
                    const meta = ROUND_META[rk]
                    const range = roundTimes[rk]
                    const mins = diffMinutes(range.start, range.end)
                    const isOdd = mins <= 0 || mins !== meta.durationMins
                    return (
                      <div key={rk} className="space-y-1">
                        <div className="grid grid-cols-[92px_1fr_1fr] items-end gap-2">
                          <div className="flex h-10 items-center text-xs font-bold text-foreground">
                            {meta.label}
                          </div>
                          <div className="space-y-1">
                            <Label className="text-[11px] font-semibold">Từ</Label>
                            <Select
                              value={range.start}
                              disabled={isReadOnly}
                              onValueChange={(v) => handleRoundStartChange(rk, v)}
                            >
                              <SelectTrigger className="h-10 rounded-[10px] text-sm tabular-nums">
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent
                                position="popper"
                                sideOffset={4}
                                className="max-h-[min(14rem,var(--radix-select-content-available-height))]"
                              >
                                {TIME_OPTIONS_24H.map((t) => (
                                  <SelectItem key={t} value={t} className="tabular-nums">
                                    {t}
                                  </SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          </div>
                          <div className="space-y-1">
                            <Label className="text-[11px] font-semibold">Đến</Label>
                            <Select
                              value={range.end}
                              disabled={isReadOnly}
                              onValueChange={(v) =>
                                setRoundTimes((prev) => ({
                                  ...prev,
                                  [rk]: { ...prev[rk], end: v },
                                }))
                              }
                            >
                              <SelectTrigger className="h-10 rounded-[10px] text-sm tabular-nums">
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent
                                position="popper"
                                sideOffset={4}
                                className="max-h-[min(14rem,var(--radix-select-content-available-height))]"
                              >
                                {TIME_OPTIONS_24H.map((t) => (
                                  <SelectItem key={t} value={t} className="tabular-nums">
                                    {t}
                                  </SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          </div>
                        </div>
                        {mins <= 0 ? (
                          <p className="text-[11px] text-destructive">Giờ kết thúc phải sau giờ bắt đầu.</p>
                        ) : isOdd ? (
                          <p className="text-[11px] text-amber-700 dark:text-amber-400">
                            Thời lượng {mins} phút (mặc định {meta.durationMins}).
                          </p>
                        ) : null}
                      </div>
                    )
                  })}
                </div>

                <Button
                  type="button"
                  variant="outline"
                  disabled={isReadOnly || createOrUpdateDraftMutation.isPending}
                  onClick={() => {
                    setSlotFormError(null)
                    createOrUpdateDraftMutation.mutate()
                  }}
                  className="mt-1 h-10 rounded-[10px] border-[#0E7C5A] text-sm font-semibold text-[#0B5E44] hover:bg-[#E3F4EC]/50"
                >
                  {createOrUpdateDraftMutation.isPending && <Spinner className="mr-2 size-4" />}
                  {draft ? 'Cập nhật lịch & sinh lại bản nháp' : 'Tạo lịch & Sinh bản nháp'}
                </Button>
              </div>
            </div>

            {/* Right Column: 2 · BẢN NHÁP */}
            <div className="flex min-h-0 flex-col bg-[#F6F8F7] lg:h-full dark:bg-muted/20">
              <div className="min-h-0 lg:flex-1 lg:overflow-y-auto">
                <div className="flex flex-col gap-3 p-6">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-xs font-bold tracking-wider text-[#0B5E44] dark:text-emerald-400">
                      2 · BẢN NHÁP · MẪU “{activeTemplateName.toUpperCase()}”
                    </div>
                    {dirty && (
                      <span className="rounded-full bg-[#FFF3DC] px-2.5 py-0.5 text-xs font-medium text-[#6B4200]">
                        Đã sửa tay
                      </span>
                    )}
                  </div>

                  {/* Screen 10: Status banners after send */}
                  {draft?.status === 'sending' && (
                    <Alert className="border-[#DDE5E1] bg-[#EEF3F1]">
                      <Info className="size-4" />
                      <AlertTitle className="text-sm font-semibold">Đang gửi...</AlertTitle>
                      <AlertDescription className="text-xs">
                        Nút bị khoá. Đóng cửa sổ không huỷ việc gửi.
                      </AlertDescription>
                    </Alert>
                  )}

                  {draft?.status === 'sent' && (
                    <Alert className="border-[#B7DFCB] bg-[#E3F4EC] text-[#0B5E44]">
                      <CheckCircle2 className="size-4 text-[#0B5E44]" />
                      <AlertTitle className="text-sm font-semibold">
                        Đã gửi{draft.sentAt ? ` lúc ${new Date(draft.sentAt).toLocaleString('vi-VN')}` : ''}
                      </AlertTitle>
                      <AlertDescription className="mt-1.5 space-y-2 text-xs">
                        <p>Bản nháp chuyển sang chỉ đọc. Trạng thái ứng viên: Đã mời phỏng vấn.</p>
                        <div className="flex flex-wrap gap-2">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            className="h-8 bg-background text-xs text-foreground"
                            onClick={() => {
                              setDraft(null)
                              setDirty(false)
                              toast.info('Chỉnh sửa ngày/giờ ở cột trái rồi bấm "Tạo lịch & Sinh bản nháp" để đổi lịch.')
                            }}
                          >
                            Đổi lịch (tạo bản nháp mới)
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            className="h-8 bg-background text-xs text-foreground"
                            onClick={() => setSentDetailOpen(true)}
                          >
                            Xem email đã gửi
                          </Button>
                        </div>
                      </AlertDescription>
                    </Alert>
                  )}

                  {draft?.status === 'failed' && (
                    <Alert variant="destructive">
                      <XCircle className="size-4" />
                      <AlertTitle className="text-sm font-semibold">
                        Gửi thất bại: {draft.lastSendError || 'Không thể gửi email'}
                      </AlertTitle>
                      <AlertDescription className="mt-1.5 space-y-2 text-xs">
                        <p>
                          Ứng viên chưa được chuyển sang Đã mời.
                          {lastRequestId ? ` Mã tham chiếu: ${lastRequestId}.` : ''}
                        </p>
                        <div className="flex flex-wrap gap-2">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            className="h-8 bg-background text-xs text-foreground"
                            onClick={() => {
                              setFixEmailValue('')
                              setFixAddressOpen(true)
                            }}
                          >
                            Sửa địa chỉ
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            className="h-8 bg-background text-xs text-foreground"
                            disabled={!canClickSend || sendMutation.isPending}
                            onClick={() => sendMutation.mutate()}
                          >
                            Thử lại
                          </Button>
                        </div>
                      </AlertDescription>
                    </Alert>
                  )}

                  {draft?.status === 'unknown' && (
                    <Alert className="border-[#E9B27A] bg-[#FFE9D2] text-[#5A3000]">
                      <AlertTriangle className="size-4 text-[#5A3000]" />
                      <AlertTitle className="text-sm font-semibold">Chưa xác định email đã đi hay chưa</AlertTitle>
                      <AlertDescription className="mt-1.5 space-y-2 text-xs">
                        <p>
                          Máy chủ dừng giữa chừng. Hãy kiểm tra hộp Đã gửi của HR rồi chọn. Hệ thống không tự gửi lại.
                        </p>
                        <div className="flex flex-wrap gap-2">
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-8 bg-background text-xs text-foreground"
                            onClick={() => persistLocalDraft('sent', { sentAt: new Date().toISOString() })}
                          >
                            Đã gửi rồi
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-8 bg-background text-xs text-foreground"
                            onClick={() => persistLocalDraft('draft')}
                          >
                            Chưa gửi, soạn lại
                          </Button>
                        </div>
                      </AlertDescription>
                    </Alert>
                  )}

                  {serverInfos.length > 0 && (
                    <Alert>
                      <Info className="size-4" />
                      <AlertDescription className="text-xs">
                        {serverInfos.map((info, idx) => (
                          <div key={idx}>{info.message}</div>
                        ))}
                      </AlertDescription>
                    </Alert>
                  )}

                  {/* Envelope Card (Screen 3) */}
                  <div className="space-y-1.5 rounded-xl border bg-background px-4 py-2.5 text-xs">
                    <div className="flex items-center gap-2">
                      <span className="w-16 shrink-0 text-muted-foreground">Đến</span>
                      <span className="font-medium text-foreground">
                        {displayToEmail} <span className="text-muted-foreground">(lấy từ hồ sơ)</span>
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="w-16 shrink-0 text-muted-foreground">CC</span>
                      <Input
                        value={ccInput}
                        disabled={isReadOnly}
                        onChange={(e) => {
                          setCcInput(e.target.value)
                          setDirty(true)
                        }}
                        placeholder="interviewer@company.com"
                        className="h-8 rounded-lg text-xs"
                      />
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="w-16 shrink-0 text-muted-foreground">Reply-To</span>
                      <span className="text-foreground">{user?.email || 'HR phụ trách'}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="w-16 shrink-0 text-muted-foreground">Tiêu đề</span>
                      <Input
                        value={draft || manualSubjectEdited ? subjectInput : localPreviewSubject}
                        disabled={isReadOnly}
                        onChange={(e) => {
                          setSubjectInput(e.target.value)
                          setManualSubjectEdited(true)
                          setDirty(true)
                        }}
                        className="h-8 rounded-lg text-xs"
                      />
                    </div>
                  </div>

                  {/* Formatting Toolbar (Screen 3) */}
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={isReadOnly}
                      onClick={() => {
                        if (!draft && !manualBodyEdited) setBodyInput(buildLocalBodyText())
                        setManualBodyEdited(true)
                        wrapBodySelection('**', '**')
                      }}
                      className="h-8 w-8 p-0 text-xs font-bold"
                      title="In đậm"
                    >
                      B
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={isReadOnly}
                      onClick={() => {
                        if (!draft && !manualBodyEdited) setBodyInput(buildLocalBodyText())
                        setManualBodyEdited(true)
                        wrapBodySelection('_', '_')
                      }}
                      className="h-8 w-8 p-0 text-xs italic"
                      title="In nghiêng"
                    >
                      I
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={isReadOnly}
                      onClick={() => {
                        if (!draft && !manualBodyEdited) setBodyInput(buildLocalBodyText())
                        setManualBodyEdited(true)
                        wrapBodySelection('[', '](https://...)')
                      }}
                      className="h-8 px-2 text-xs"
                    >
                      Link
                    </Button>
                    <Button
                      type="button"
                      variant={isEditingBody ? 'secondary' : 'outline'}
                      size="sm"
                      disabled={isReadOnly}
                      onClick={() => {
                        if (isEditingBody) {
                          setIsEditingBody(false)
                        } else {
                          enterManualBodyEdit()
                        }
                      }}
                      className="h-8 px-2.5 text-xs"
                    >
                      <Pencil className="mr-1 size-3" /> {isEditingBody ? 'Xem bản render' : 'Sửa nội dung'}
                    </Button>
                  </div>

                  {/* Email Body (Editable or Live Preview) */}
                  {isEditingBody ? (
                    <div className="space-y-2 rounded-xl border-2 border-[#0E7C5A] bg-background p-4">
                      <Textarea
                        ref={bodyTextareaRef}
                        rows={12}
                        value={bodyInput}
                        disabled={isReadOnly}
                        onChange={(e) => {
                          setBodyInput(e.target.value)
                          setManualBodyEdited(true)
                          setDirty(true)
                        }}
                        className="font-mono text-xs leading-relaxed"
                      />
                      <div className="space-y-1">
                        <Label className="text-[11px] text-muted-foreground">
                          Lý do gửi ngoại lệ (nếu có cảnh báo)
                        </Label>
                        <Input
                          value={overrideReason}
                          disabled={isReadOnly}
                          onChange={(e) => {
                            setOverrideReason(e.target.value)
                            setDirty(true)
                          }}
                          placeholder="VD: Ứng viên đồng ý lịch gấp"
                          className="h-8 text-xs"
                        />
                      </div>
                    </div>
                  ) : draft ? (
                    <div
                      onClick={enterManualBodyEdit}
                      title={isReadOnly ? undefined : 'Bấm để chỉnh sửa nội dung email'}
                      className={cn(
                        'flex-1 rounded-xl border-2 border-[#0E7C5A] bg-background p-5 text-sm leading-relaxed',
                        !isReadOnly && 'cursor-text',
                      )}
                    >
                      <pre className="whitespace-pre-wrap break-words font-sans text-sm leading-relaxed text-foreground">
                        {hydrateWithContact(draft.renderedBodyText)}
                      </pre>
                    </div>
                  ) : manualBodyEdited ? (
                    <div
                      onClick={enterManualBodyEdit}
                      title="Bấm để chỉnh sửa nội dung email"
                      className="flex-1 cursor-text rounded-xl border-2 border-[#0E7C5A] bg-background p-5 text-sm leading-relaxed"
                    >
                      <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-foreground">
                        {bodyInput}
                      </pre>
                    </div>
                  ) : (
                    <div
                      onClick={enterManualBodyEdit}
                      title="Bấm để chỉnh sửa nội dung email"
                      className="flex flex-1 cursor-text flex-col gap-3 rounded-xl border-2 border-[#0E7C5A] bg-background p-5 text-sm leading-relaxed text-foreground"
                    >
                      <p className="m-0">Kính gửi {displayCandidateName},</p>
                      <p className="m-0">
                        Cảm ơn bạn đã quan tâm và ứng tuyển vào vị trí {displayPosition} tại ScreeningAI. Sau khi xem
                        xét hồ sơ, chúng tôi nhận thấy bạn phù hợp với yêu cầu tuyển dụng và mong muốn mời bạn tham
                        gia buổi phỏng vấn để trao đổi chi tiết hơn về công việc.
                      </p>
                      <ul className="m-0 list-disc space-y-1 pl-5">
                        <li>
                          Thời gian: <b>{dateInfo.full}</b>{' '}
                          {orderedSelected.map((rk, idx) => (
                            <span key={rk}>
                              {idx > 0 ? ' · ' : '('}
                              {ROUND_META[rk].label}{' '}
                              <span className="rounded bg-[#E3F4EC] px-1 font-semibold text-[#0B5E44]">
                                {roundTimes[rk].start}–{roundTimes[rk].end}
                              </span>
                              {idx === orderedSelected.length - 1 ? ')' : ''}
                            </span>
                          ))}
                        </li>
                        <li>
                          {slotMode === 'online' ? 'Link phòng họp online' : 'Địa điểm'}:{' '}
                          {slotLocation.trim() ? (
                            slotLocation.trim()
                          ) : (
                            <span className="rounded bg-[#FDE8E8] px-1 text-[#9B1C1C]">[chưa có địa điểm]</span>
                          )}
                          {slotMode === 'offline' && googleMapsUrl.trim() && ` · Bản đồ: ${googleMapsUrl.trim()}`}
                        </li>
                        <li>
                          Người liên hệ: {user?.fullName || 'Phòng Nhân sự'} · {user?.email || 'hr@company.com'}
                        </li>
                      </ul>
                      <p className="m-0">
                        Vui lòng xác nhận sự tham gia của bạn bằng cách phản hồi email này trước {dateInfo.full}. Nếu
                        bạn có bất kỳ câu hỏi nào, đừng ngần ngại liên hệ với chúng tôi qua thông tin trên.
                      </p>
                      <p className="m-0">Rất mong được gặp bạn trong buổi phỏng vấn!</p>
                      <p className="m-0">
                        Trân trọng,
                        <br />
                        {user?.fullName || 'Phòng Nhân sự'}
                        <br />
                        {ROLE_LABELS[user?.role ?? ''] || 'HR Manager'} · ScreeningAI · {user?.email || 'hr@company.com'}
                      </p>
                    </div>
                  )}

                  <p className="text-[11px] text-muted-foreground">
                    Bấm vào nội dung hoặc nút <strong>Sửa nội dung</strong> để chỉnh sửa bằng tay.
                  </p>
                </div>
              </div>

              {/* Right Panel Footer (Screen 3) */}
              <div className="flex shrink-0 flex-wrap items-center justify-end gap-2.5 border-t bg-background px-6 py-3">
                <Button
                  type="button"
                  variant="outline"
                  className="h-10 rounded-[10px] px-4 text-sm font-semibold"
                  disabled={isReadOnly || saveDraftMutation.isPending || createOrUpdateDraftMutation.isPending}
                  onClick={() => {
                    if (draft) {
                      saveDraftMutation.mutate()
                    } else {
                      setSlotFormError(null)
                      createOrUpdateDraftMutation.mutate()
                    }
                  }}
                >
                  {(saveDraftMutation.isPending || createOrUpdateDraftMutation.isPending) && (
                    <Spinner className="mr-1.5 size-3.5" />
                  )}
                  <Save className="mr-1.5 size-3.5" /> Lưu nháp
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  className="h-10 rounded-[10px] px-4 text-sm font-semibold"
                  disabled={!draft || dirty || totalErrorCount > 0 || previewSendMutation.isPending}
                  onClick={() => previewSendMutation.mutate()}
                >
                  {previewSendMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
                  Gửi thử cho tôi
                </Button>
                <Button
                  type="button"
                  className="h-10 rounded-[10px] bg-[#0E7C5A] px-5 text-sm font-semibold text-white hover:bg-[#0B5E44]"
                  disabled={!canClickSend || sendMutation.isPending}
                  onClick={() => {
                    setConfirmChecked(false)
                    setConfirmSendOpen(true)
                  }}
                >
                  {sendMutation.isPending ? (
                    <Spinner className="mr-1.5 size-4" />
                  ) : (
                    <Send className="mr-1.5 size-4" />
                  )}
                  {totalErrorCount > 0 ? `Gửi (còn ${totalErrorCount} lỗi)` : 'Xác nhận và gửi'}
                </Button>
              </div>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Screen 11: Issues & Warnings Panel */}
      <Dialog open={issuesDialogOpen} onOpenChange={setIssuesDialogOpen}>
        <DialogContent className="sm:max-w-[480px]">
          <DialogHeader>
            <DialogTitle className="text-lg font-bold">Cần xử lý trước khi gửi</DialogTitle>
            <DialogDescription className="text-xs">
              Cảnh báo đã xác nhận sẽ hiện lại nếu bạn đổi giờ hoặc ngày.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            {(locationMissing || serverErrors.length > 0) && (
              <div className="space-y-2">
                <div className="text-xs font-bold text-[#0B5E44]">Lỗi ({totalErrorCount}) · chặn gửi</div>
                {locationMissing && (
                  <div className="flex items-start gap-3 rounded-[10px] border border-[#F1B8B8] bg-[#FDE8E8] p-3 text-xs">
                    <span className="grid size-5 shrink-0 place-items-center rounded-full bg-[#9B1C1C] font-bold text-white">
                      !
                    </span>
                    <div className="flex-1">
                      <div className="font-bold text-[#9B1C1C]">
                        {slotMode === 'online' ? 'Thiếu link họp' : 'Thiếu địa điểm'}
                      </div>
                      <div className="text-muted-foreground">Nhập thông tin ở cột trái.</div>
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="h-7 px-2 text-xs text-[#0B5E44]"
                      onClick={() => {
                        setIssuesDialogOpen(false)
                        locationInputRef.current?.focus()
                      }}
                    >
                      Đi tới trường
                    </Button>
                  </div>
                )}
                {serverErrors.map((e, i) => (
                  <div
                    key={i}
                    className="flex items-start gap-3 rounded-[10px] border border-[#F1B8B8] bg-[#FDE8E8] p-3 text-xs"
                  >
                    <span className="grid size-5 shrink-0 place-items-center rounded-full bg-[#9B1C1C] font-bold text-white">
                      !
                    </span>
                    <div className="flex-1">
                      <div className="font-bold text-[#9B1C1C]">{e.code}</div>
                      <div className="text-muted-foreground">{e.message}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {totalWarningCount > 0 && (
              <div className="space-y-2">
                <div className="text-xs font-bold text-[#0B5E44]">Cảnh báo ({totalWarningCount}) · cần bạn xác nhận</div>
                {untrustedOnlineLink && (
                  <div className="flex items-start gap-3 rounded-[10px] border border-[#EBCB8B] bg-[#FFF3DC] p-3 text-xs">
                    <span className="grid size-5 shrink-0 place-items-center rounded-full bg-[#B9812A] font-bold text-white">
                      {onlineLinkAcked ? '✓' : '!'}
                    </span>
                    <div className="flex-1">
                      <div className="font-bold">Link không thuộc Meet, Zoom, Teams</div>
                      <div className="text-muted-foreground">Kiểm tra lại trước khi gửi.</div>
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-7 text-xs"
                      onClick={() => setOnlineLinkAcked((v) => !v)}
                    >
                      {onlineLinkAcked ? 'Hoàn tác' : 'Tôi đã xem'}
                    </Button>
                  </div>
                )}
                {serverWarnings.map((w) => {
                  const isAcked = ackedCodes.includes(w.code)
                  return (
                    <div
                      key={w.code}
                      className={cn(
                        'flex items-start gap-3 rounded-[10px] border p-3 text-xs',
                        isAcked ? 'border-[#DDE5E1] bg-[#F6F8F7]' : 'border-[#EBCB8B] bg-[#FFF3DC]',
                      )}
                    >
                      <span
                        className={cn(
                          'grid size-5 shrink-0 place-items-center rounded-full font-bold text-white',
                          isAcked ? 'bg-[#0E7C5A]' : 'bg-[#B9812A]',
                        )}
                      >
                        {isAcked ? '✓' : '!'}
                      </span>
                      <div className="flex-1">
                        <div className="font-bold">{w.message}</div>
                        <div className="text-muted-foreground">
                          {isAcked ? 'Đã xác nhận bởi bạn.' : 'Kiểm tra lại nếu không chủ ý.'}
                        </div>
                      </div>
                      <Button
                        type="button"
                        variant={isAcked ? 'ghost' : 'outline'}
                        size="sm"
                        className="h-7 text-xs"
                        onClick={() =>
                          setAckedCodes((prev) =>
                            isAcked ? prev.filter((c) => c !== w.code) : [...prev, w.code],
                          )
                        }
                      >
                        {isAcked ? 'Hoàn tác' : 'Tôi đã xem'}
                      </Button>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>

      {/* Screen 9: Final Confirmation Dialog */}
      <AlertDialog open={confirmSendOpen} onOpenChange={setConfirmSendOpen}>
        <AlertDialogContent className="max-w-[94vw] overflow-hidden sm:max-w-[540px]">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-lg font-bold">Xác nhận gửi email mời phỏng vấn</AlertDialogTitle>
            <AlertDialogDescription className="text-xs">
              Kiểm tra đúng người, đúng giờ. Hệ thống chỉ gửi sau khi bạn bấm xác nhận.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <div className="min-w-0 space-y-3 text-xs">
            <div className="grid grid-cols-[96px_minmax(0,1fr)] gap-x-3 gap-y-2 rounded-xl border bg-background p-4">
              <span className="text-muted-foreground">Gửi tới</span>
              <span className="min-w-0 break-words">
                <strong>{draft?.candidateName}</strong> · {draft?.maskedToEmail}
              </span>
              <span className="text-muted-foreground">Vị trí</span>
              <span className="min-w-0 break-words">{displayPosition}</span>
              <span className="text-muted-foreground">Thời gian</span>
              <strong className="min-w-0 break-words">{draft?.formattedTimeRange}</strong>
              <span className="text-muted-foreground">
                {draft?.slot.mode === 'online' ? 'Link họp' : 'Địa điểm'}
              </span>
              <span className="min-w-0 break-all">{draft?.slot.locationOrLink}</span>
              {draft?.formattedDeadline && (
                <>
                  <span className="text-muted-foreground">Hạn phản hồi</span>
                  <span>{draft.formattedDeadline}</span>
                </>
              )}
            </div>

            {ackedCodes.length > 0 && (
              <div className="rounded-[10px] border border-[#EBCB8B] bg-[#FFF3DC] p-3 text-xs text-[#6B4200]">
                {ackedCodes.length} cảnh báo đã được bạn xác nhận trước khi gửi.
              </div>
            )}

            <label className="flex cursor-pointer items-center gap-2 text-sm font-semibold">
              <Checkbox checked={confirmChecked} onCheckedChange={(c) => setConfirmChecked(Boolean(c))} />
              Tôi đã kiểm tra người nhận và giờ phỏng vấn
            </label>
          </div>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={sendMutation.isPending}>Quay lại sửa</AlertDialogCancel>
            <AlertDialogAction
              disabled={!confirmChecked || sendMutation.isPending}
              className="bg-[#0E7C5A] text-white hover:bg-[#0B5E44]"
              onClick={(e) => {
                e.preventDefault()
                sendMutation.mutate()
              }}
            >
              {sendMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
              Gửi email
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* Screen 12: View Sent Email & Reschedule */}
      <Dialog open={sentDetailOpen} onOpenChange={setSentDetailOpen}>
        <DialogContent className="sm:max-w-[740px]">
          <DialogHeader>
            <div className="flex flex-wrap items-center justify-between gap-2 pr-6">
              <DialogTitle className="text-lg font-bold">Email đã gửi · {draft?.candidateName}</DialogTitle>
              <span className="rounded-full bg-[#E3F4EC] px-3 py-1 text-xs font-semibold text-[#0B5E44]">
                {draft?.formattedDeadline ? `Chờ phản hồi · hạn ${draft.formattedDeadline}` : 'Đã gửi phỏng vấn'}
              </span>
            </div>
          </DialogHeader>
          {draft && (
            <div className="space-y-3 text-xs">
              <div className="grid grid-cols-[90px_1fr] gap-x-3 gap-y-1.5 rounded-xl border p-3.5">
                <span className="text-muted-foreground">Gửi lúc</span>
                <span>{draft.sentAt ? new Date(draft.sentAt).toLocaleString('vi-VN') : '—'}</span>
                <span className="text-muted-foreground">Tới</span>
                <span>{draft.maskedToEmail}</span>
                <span className="text-muted-foreground">CC</span>
                <span>{draft.ccEmails.length > 0 ? draft.ccEmails.join(', ') : 'Không có'}</span>
                <span className="text-muted-foreground">Lịch</span>
                <span className="font-semibold">{draft.formattedTimeRange}</span>
              </div>
              <div className="space-y-2 rounded-xl bg-[#F6F8F7] p-4 dark:bg-muted/30">
                <div className="text-sm font-bold">{draft.renderedSubject}</div>
                <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap font-sans text-xs leading-relaxed">
                  {draft.renderedBodyText}
                </pre>
                <p className="text-[11px] text-muted-foreground">Nội dung chỉ đọc. Email đã gửi không thể sửa.</p>
              </div>
              <div className="rounded-[10px] border border-[#EBCB8B] bg-[#FFF3DC] p-3 text-xs text-[#6B4200]">
                Đổi lịch tạo <strong>bản nháp mới</strong>, email này vẫn giữ nguyên. Ứng viên chỉ nhận thư mới sau khi bạn bấm gửi.
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    void navigator.clipboard.writeText(`${draft.renderedSubject}\n\n${draft.renderedBodyText}`)
                    toast.success('Đã sao chép nội dung email.')
                  }}
                >
                  <Copy className="mr-1.5 size-3.5" /> Sao chép nội dung
                </Button>
                <div className="flex gap-2">
                  <Button type="button" variant="outline" onClick={() => setSentDetailOpen(false)}>
                    Đóng
                  </Button>
                  <Button
                    type="button"
                    className="bg-[#0E7C5A] text-white hover:bg-[#0B5E44]"
                    onClick={() => {
                      setSentDetailOpen(false)
                      setDraft(null)
                      setDirty(false)
                      toast.info('Chỉnh ngày/giờ ở cột trái rồi bấm "Tạo lịch & Sinh bản nháp" để đổi lịch.')
                    }}
                  >
                    Đổi lịch (tạo bản nháp mới)
                  </Button>
                </div>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Screen 14: Fix Recipient Email on Send Failure */}
      <Dialog open={fixAddressOpen} onOpenChange={setFixAddressOpen}>
        <DialogContent className="sm:max-w-[500px]">
          <DialogHeader>
            <DialogTitle className="text-lg font-bold">Sửa địa chỉ email</DialogTitle>
          </DialogHeader>
          <div className="space-y-3 text-xs">
            <Alert variant="destructive">
              <XCircle className="size-4" />
              <AlertDescription className="text-xs">
                <strong>Gửi thất bại:</strong> {draft?.lastSendError || 'Địa chỉ email không hợp lệ.'}
                {lastRequestId ? ` Mã tham chiếu: ${lastRequestId}.` : ''}
              </AlertDescription>
            </Alert>
            <div className="space-y-1">
              <Label className="text-xs font-semibold">Địa chỉ hiện tại</Label>
              <div className="flex h-10 items-center rounded-[10px] border bg-muted/40 px-3 text-sm text-muted-foreground">
                {draft?.maskedToEmail}
              </div>
            </div>
            <div className="space-y-1">
              <Label htmlFor="fix-email-input" className="text-xs font-semibold">
                Địa chỉ mới
              </Label>
              <Input
                id="fix-email-input"
                type="email"
                value={fixEmailValue}
                onChange={(e) => setFixEmailValue(e.target.value)}
                placeholder="candidate@example.com"
                className={cn('h-10 rounded-[10px] text-sm', fixEmailTrimmed && !fixEmailValid && 'border-[#9B1C1C]')}
              />
              {fixEmailTrimmed && !fixEmailValid && (
                <p className="text-[11px] text-[#9B1C1C]">
                  Chưa đúng định dạng, thiếu phần đuôi (ví dụ .com, .vn).
                </p>
              )}
            </div>
            <label className="flex cursor-pointer items-start gap-2">
              <Checkbox checked={fixUpdateProfile} onCheckedChange={(c) => setFixUpdateProfile(Boolean(c))} />
              <span>
                <span className="font-medium">Cập nhật cho lần gửi này</span>
                <br />
                <span className="text-muted-foreground">Email mới sẽ dùng để gửi lại bản nháp hiện tại.</span>
              </span>
            </label>
            <div className="flex justify-end gap-2 border-t pt-3">
              <Button type="button" variant="outline" onClick={() => setFixAddressOpen(false)}>
                Huỷ
              </Button>
              <Button
                type="button"
                className="bg-[#0E7C5A] text-white hover:bg-[#0B5E44]"
                disabled={!fixEmailValid || fixEmailAndRetryMutation.isPending}
                onClick={() => fixEmailAndRetryMutation.mutate()}
              >
                {fixEmailAndRetryMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
                Lưu và thử lại
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Screen 7: Template Picker Dialog */}
      <Dialog open={templateDialogOpen} onOpenChange={setTemplateDialogOpen}>
        <DialogContent className="flex h-[84vh] max-w-[94vw] flex-col gap-0 overflow-hidden p-0 sm:max-w-5xl">
          <DialogHeader className="shrink-0 border-b px-6 py-4">
            <DialogTitle className="text-lg font-bold">Chọn mail mẫu</DialogTitle>
          </DialogHeader>
          <div className="grid min-h-0 flex-1 divide-x lg:grid-cols-[340px_1fr]">
            <div className="flex min-h-0 flex-col bg-[#F6F8F7] p-4 dark:bg-muted/20">
              <div className="space-y-2.5 pb-3">
                <Input
                  value={tplSearch}
                  onChange={(e) => setTplSearch(e.target.value)}
                  placeholder="Tìm mẫu"
                  className="h-9 bg-background text-xs"
                />
                <div className="flex flex-wrap gap-1.5">
                  <Select value={tplFilterMode} onValueChange={setTplFilterMode}>
                    <SelectTrigger className="h-7 w-28 bg-background text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">Mọi hình thức</SelectItem>
                      <SelectItem value="online">Online</SelectItem>
                      <SelectItem value="offline">Trực tiếp</SelectItem>
                    </SelectContent>
                  </Select>
                  <Select value={tplFilterLocale} onValueChange={setTplFilterLocale}>
                    <SelectTrigger className="h-7 w-28 bg-background text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">Mọi ngôn ngữ</SelectItem>
                      <SelectItem value="vi">Tiếng Việt</SelectItem>
                      <SelectItem value="en">English</SelectItem>
                    </SelectContent>
                  </Select>
                  <button
                    type="button"
                    onClick={() => setTplOnlyFav((v) => !v)}
                    className={cn(
                      'rounded-full border px-2.5 py-0.5 text-xs font-medium',
                      tplOnlyFav ? 'border-[#0E7C5A] bg-[#E3F4EC] text-[#0B5E44]' : 'bg-background',
                    )}
                  >
                    ★ Yêu thích
                  </button>
                </div>
              </div>
              <ScrollArea className="min-h-0 flex-1 pr-1">
                <div className="space-y-2">
                  {modalTemplates.map((tpl) => {
                    const isFav = effectiveFavIds.has(tpl.id)
                    return (
                      <div
                        key={tpl.id}
                        onClick={() => void handleSelectPreviewTemplate(tpl)}
                        className={cn(
                          'cursor-pointer rounded-[10px] border p-3 text-xs transition',
                          selectedTemplate?.id === tpl.id
                            ? 'border-2 border-[#0E7C5A] bg-[#E3F4EC]/70'
                            : 'bg-background hover:bg-muted/30',
                        )}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-foreground">{tpl.name}</span>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation()
                              toggleFavorite(tpl.id)
                            }}
                            aria-label="Đánh dấu yêu thích"
                            className={cn('p-0.5', isFav ? 'text-[#B9812A]' : 'text-muted-foreground')}
                          >
                            <Star className="size-3.5" fill={isFav ? 'currentColor' : 'none'} />
                          </button>
                        </div>
                        <div className="mt-1 text-[11px] text-muted-foreground">
                          {tpl.scope === 'system' ? 'Hệ thống' : tpl.scope === 'team' ? 'Cả team' : 'Cá nhân'} · phiên bản {tpl.version}
                          {tpl.recommended ? ' · Gợi ý' : ''}
                        </div>
                      </div>
                    )
                  })}
                </div>
              </ScrollArea>
            </div>

            <div className="flex min-h-0 flex-col p-5">
              {selectedTemplate && templatePreview ? (
                <div className="flex min-h-0 flex-1 flex-col gap-3">
                  <div className="text-xs font-bold tracking-wider text-[#0B5E44]">
                    XEM TRƯỚC ĐÃ ĐIỀN DỮ LIỆU CỦA {displayCandidateName.toUpperCase()} (chưa áp dụng)
                  </div>
                  <Tabs defaultValue="preview" className="flex min-h-0 flex-1 flex-col">
                    <TabsList className="h-8 w-fit">
                      <TabsTrigger value="preview" className="text-xs">
                        Xem trước dữ liệu thật
                      </TabsTrigger>
                      <TabsTrigger value="raw" className="text-xs">
                        Khuôn biến
                      </TabsTrigger>
                    </TabsList>
                    <TabsContent value="preview" className="mt-2 min-h-0 flex-1 overflow-y-auto rounded-xl border p-4 text-xs">
                      <div className="border-b pb-2 font-semibold">{templatePreview.subject}</div>
                      <pre className="mt-2 whitespace-pre-wrap font-sans leading-relaxed">{templatePreview.bodyText}</pre>
                    </TabsContent>
                    <TabsContent value="raw" className="mt-2 min-h-0 flex-1 overflow-y-auto rounded-xl border p-4 text-xs">
                      <div className="border-b pb-2 font-mono font-semibold">{selectedTemplate.subjectTpl}</div>
                      <pre className="mt-2 whitespace-pre-wrap font-mono leading-relaxed">{selectedTemplate.bodyTpl}</pre>
                    </TabsContent>
                  </Tabs>
                  {dirty && (
                    <div className="rounded-[10px] border border-[#EBCB8B] bg-[#FFF3DC] p-2.5 text-xs text-[#6B4200]">
                      Bản nháp hiện tại có phần bạn đã sửa tay. Chọn cách áp dụng:
                    </div>
                  )}
                  <div className="flex justify-end gap-2 pt-1">
                    <Button type="button" variant="outline" onClick={() => setTemplateDialogOpen(false)}>
                      Huỷ
                    </Button>
                    {dirty && (
                      <Button
                        type="button"
                        variant="outline"
                        disabled={applyTplMutation.isPending}
                        onClick={() =>
                          applyTplMutation.mutate({ templateId: selectedTemplate.id, mode: 'subject_only' })
                        }
                      >
                        Giữ nội dung, chỉ đổi tiêu đề
                      </Button>
                    )}
                    <Button
                      type="button"
                      className="bg-[#0E7C5A] text-white hover:bg-[#0B5E44]"
                      disabled={applyTplMutation.isPending}
                      onClick={() =>
                        applyTplMutation.mutate({ templateId: selectedTemplate.id, mode: 'replace_all' })
                      }
                    >
                      {applyTplMutation.isPending && <Spinner className="mr-1.5 size-3.5" />}
                      Thay thế toàn bộ
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex h-full items-center justify-center text-xs text-muted-foreground">
                  {draft
                    ? 'Chọn một mẫu bên trái để xem trước dữ liệu thật'
                    : 'Bấm "Tạo lịch & Sinh bản nháp" trước để xem trước dữ liệu ứng viên'}
                </div>
              )}
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Confirm Replace vs Subject-only when clicking chip directly while dirty */}
      <AlertDialog open={pendingApplyMode !== null} onOpenChange={(o) => !o && setPendingApplyMode(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Bạn đã chỉnh sửa thủ công bản nháp</AlertDialogTitle>
            <AlertDialogDescription className="text-xs">
              Chọn <strong>Thay thế toàn bộ</strong> để ghi đè khuôn mới, hoặc <strong>Chỉ đổi tiêu đề</strong> để giữ nguyên nội dung đang soạn.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Huỷ</AlertDialogCancel>
            <Button
              variant="outline"
              onClick={() =>
                pendingApplyMode &&
                applyTplMutation.mutate({ templateId: pendingApplyMode.id, mode: 'subject_only' })
              }
            >
              Chỉ đổi tiêu đề
            </Button>
            <AlertDialogAction
              onClick={() =>
                pendingApplyMode &&
                applyTplMutation.mutate({ templateId: pendingApplyMode.id, mode: 'replace_all' })
              }
            >
              Thay thế toàn bộ
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* Screen 8: Upload Old Email to Create Template */}
      <EmailTemplateUploadDialog
        open={uploadDialogOpen}
        onOpenChange={setUploadDialogOpen}
        onCreated={(id, fav) => {
          setTplRefreshKey((k) => k + 1)
          if (fav) toggleFavorite(id)
        }}
      />

      {/* Screen 13: Team Template Approval */}
      <EmailTemplateReviewDialog open={reviewDialogOpen} onOpenChange={setReviewDialogOpen} />
    </>
  )
}
