import { api } from '@/api/client'
import type {
  CreateInterviewSlotInput,
  EmailDraft,
  EmailSendResult,
  EmailTemplate,
  EmailTemplatePreview,
  InterviewerOption,
  InterviewSlot,
  TemplateUploadParseResult,
} from '@/types/interview-emails'

export async function listInterviewSlots(screeningId: string): Promise<InterviewSlot[]> {
  const { data } = await api.get<InterviewSlot[]>(`/screenings/${screeningId}/interview-slots`)
  return data
}

export async function createInterviewSlot(
  screeningId: string,
  input: CreateInterviewSlotInput,
): Promise<InterviewSlot> {
  const { data } = await api.post<InterviewSlot>(`/screenings/${screeningId}/interview-slots`, input)
  return data
}

export async function createEmailDraft(interviewId: string, templateId?: string): Promise<EmailDraft> {
  const { data } = await api.post<EmailDraft>(`/interviews/${interviewId}/email-drafts`, {
    templateId: templateId ?? null,
    ccEmails: [],
  })
  return data
}

export async function getEmailDraft(draftId: string): Promise<EmailDraft> {
  const { data } = await api.get<EmailDraft>(`/email-drafts/${draftId}`)
  return data
}

export async function patchEmailDraft(
  draftId: string,
  input: {
    version: number
    subjectTpl?: string
    bodyTpl?: string
    overrideReason?: string
    ccEmails?: string[]
    selectedCandidateEmail?: string
  },
): Promise<EmailDraft> {
  const { data } = await api.patch<EmailDraft>(`/email-drafts/${draftId}`, input)
  return data
}

export async function previewSendEmailDraft(draftId: string): Promise<EmailSendResult> {
  const { data } = await api.post<EmailSendResult>(`/email-drafts/${draftId}/preview-send`)
  return data
}

export async function sendEmailDraft(
  draftId: string,
  input: { version: number; acknowledgedIssueCodes: string[]; overrideReason?: string },
): Promise<EmailSendResult> {
  const { data } = await api.post<EmailSendResult>(`/email-drafts/${draftId}/send`, input)
  return data
}

export async function resolveUnknownEmailDraft(
  draftId: string,
  input: { outcome: 'SENT' | 'RESET_TO_DRAFT'; note: string },
): Promise<EmailDraft> {
  const { data } = await api.post<EmailDraft>(`/email-drafts/${draftId}/resolve-unknown`, input)
  return data
}

export async function listEmailTemplates(params?: {
  round?: string
  mode?: string
  locale?: string
  scope?: string
}): Promise<EmailTemplate[]> {
  const { data } = await api.get<EmailTemplate[]>('/email-templates', { params })
  return data
}

export async function previewEmailTemplate(templateId: string, interviewId: string): Promise<EmailTemplatePreview> {
  const { data } = await api.get<EmailTemplatePreview>(`/email-templates/${templateId}/preview`, {
    params: { interview_id: interviewId },
  })
  return data
}

export async function applyEmailTemplate(
  draftId: string,
  input: { templateId: string; mode: 'replace_all' | 'subject_only'; version: number },
): Promise<EmailDraft> {
  const { data } = await api.post<EmailDraft>(`/email-drafts/${draftId}/apply-template`, input)
  return data
}

export async function undoEmailTemplate(draftId: string, version: number): Promise<EmailDraft> {
  const { data } = await api.post<EmailDraft>(`/email-drafts/${draftId}/undo-template`, { version })
  return data
}

export async function saveDraftAsTemplate(
  draftId: string,
  input: { name: string; round: string; mode: 'online' | 'offline'; locale: 'vi' | 'en'; scope?: 'personal' | 'team' },
): Promise<EmailTemplate> {
  const { data } = await api.post<EmailTemplate>(`/email-drafts/${draftId}/save-as-template`, input)
  return data
}

export async function listEmailInterviewers(): Promise<InterviewerOption[]> {
  const { data } = await api.get<InterviewerOption[]>('/email-interviewers')
  return data
}

export async function createEmailTemplate(input: {
  name: string
  round: string
  mode: 'online' | 'offline'
  locale: 'vi' | 'en'
  scope: 'personal' | 'team'
  subjectTpl: string
  bodyTpl: string
}): Promise<EmailTemplate> {
  const { data } = await api.post<EmailTemplate>('/email-templates', input)
  return data
}

export async function parseUploadedEmailTemplate(
  file?: File,
  rawText?: string,
): Promise<TemplateUploadParseResult> {
  const form = new FormData()
  if (file) form.append('file', file)
  if (rawText) form.append('raw_text', rawText)
  const { data } = await api.post<TemplateUploadParseResult>('/email-templates/parse-upload', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

export async function reviewTeamEmailTemplate(
  templateId: string,
  input: { decision: 'approve' | 'reject'; reason?: string },
): Promise<EmailTemplate> {
  const { data } = await api.post<EmailTemplate>(`/email-templates/${templateId}/review`, input)
  return data
}

export async function sendStatelessEmailDraft(input: {
  screeningId: string
  roundName: 'round1' | 'round2' | 'final'
  startUtc: string
  endUtc: string
  tz?: string
  mode: 'online' | 'offline'
  locationOrLink: string
  interviewerNames: string[]
  subject: string
  bodyText: string
  ccEmails?: string[]
  toEmail?: string
  positionTitle?: string
  overrideCandidateEmail?: string
  testToSelf?: boolean
}): Promise<EmailSendResult> {
  const { data } = await api.post<EmailSendResult>('/email-drafts/send-stateless', input)
  return data
}
