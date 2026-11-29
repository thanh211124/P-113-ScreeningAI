export type ValidationSeverity = 'ERROR' | 'WARNING' | 'INFO'

export interface ValidationIssue {
  code: string
  level: ValidationSeverity
  message: string
  field: string
  requiresAck: boolean
}

export interface InterviewSlot {
  id: string
  screeningId: string
  roundName: 'round1' | 'round2' | 'final' | string
  startUtc: string
  endUtc: string
  tz: string
  mode: 'online' | 'offline'
  locationOrLink: string
  roomName: string | null
  interviewerIds: string[]
  interviewerNames: string[]
  icsUid: string
  icsSequence: number
  status: string
}

export interface CreateInterviewSlotInput {
  roundName: 'round1' | 'round2' | 'final'
  startUtc: string
  endUtc: string
  tz?: string
  mode: 'online' | 'offline'
  locationOrLink: string
  roomName?: string
  interviewerIds?: string[]
  interviewerNames: string[]
}

export interface EmailTemplate {
  id: string
  code: string
  name: string
  round: string
  mode: string
  locale: string
  subjectTpl: string
  bodyTpl: string
  scope: string
  ownerId: string | null
  ownerName?: string | null
  version: number
  parentTemplateId: string | null
  status: string
  recommended: boolean
  isSystem: boolean
}

export interface EmailTemplatePreview {
  templateId: string
  subject: string
  bodyText: string
  bodyHtml: string
  issues: ValidationIssue[]
}

export interface EmailDraft {
  id: string
  candidateId: string
  screeningId: string
  interviewId: string
  sourceTemplateId: string | null
  sourceTemplateVersion: number
  latestTemplateVersion: number | null
  subjectTpl: string
  bodyTpl: string
  renderedSubject: string
  renderedBodyText: string
  renderedBodyHtml: string
  version: number
  status: 'draft' | 'sending' | 'sent' | 'failed' | 'unknown'
  issues: ValidationIssue[]
  canSend: boolean
  hasUndo: boolean
  maskedToEmail: string
  candidateName: string
  formattedTimeRange: string
  formattedDeadline: string | null
  ccEmails: string[]
  overrideReason: string | null
  slot: InterviewSlot
  lastSendError: string | null
  sentAt: string | null
}

export interface EmailSendResult {
  draftId: string
  status: 'sent' | 'failed' | 'unknown'
  idempotencyKey: string
  providerMessageId: string | null
  sentAt: string | null
  error: string | null
}

export interface InterviewerOption {
  id: string
  fullName: string
  role: string
  department: string | null
  email: string
}

export interface DetectedVar {
  original: string
  variable: string
}

export interface DetectedPii {
  kind: 'email' | 'phone'
  value: string
  suggestedVar: string
}

export interface TemplateUploadParseResult {
  filename: string
  fileSize: number
  subjectTpl: string
  bodyTpl: string
  detectedVars: DetectedVar[]
  detectedPii: DetectedPii[]
}
