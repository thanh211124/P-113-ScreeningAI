import { api } from '@/api/client'
import { createRequestKey } from '@/lib/request-key'
import type { CompensationRequest, CompensationResult, InterviewCandidate, InterviewContact, InterviewContent, InterviewEnvelope, ManagerPreference, PlanDifficultyMode } from '@/types/interviews'

const base = (campaignId: string, screeningId: string) => `/campaigns/${campaignId}/screenings/${screeningId}`

export async function getInterviewCandidates(campaignId: string, page = 1) {
  return (await api.get<{ items: InterviewCandidate[]; total: number }>(`/campaigns/${campaignId}/interviews`, { params: { page, size: 100 } })).data
}

export async function getInterviewPlan(campaignId: string, screeningId: string) {
  return (await api.get<InterviewEnvelope>(`${base(campaignId, screeningId)}/interview/plan`)).data
}

export async function getManagerPreference(campaignId: string, screeningId: string) {
  return (await api.get<ManagerPreference>(`${base(campaignId, screeningId)}/interview/preferences`)).data
}

export async function updateManagerPreference(campaignId: string, screeningId: string, preference: Pick<ManagerPreference, 'priorityTopics' | 'interviewStyle' | 'evaluationFocus'>) {
  return (await api.put<ManagerPreference>(`${base(campaignId, screeningId)}/interview/preferences`, preference)).data
}

export async function generateInterviewPlan(campaignId: string, screeningId: string, mode: 'initial' | 'retry' | 'regenerate', expectedVersion: number, difficulty: PlanDifficultyMode = 'progressive') {
  return (await api.post<InterviewEnvelope>(`${base(campaignId, screeningId)}/interview/generations`, { mode, difficulty, expectedVersion, requestKey: createRequestKey() })).data
}

export async function updateInterviewPlan(campaignId: string, screeningId: string, content: InterviewContent, expectedVersion: number) {
  return (await api.patch<InterviewEnvelope>(`${base(campaignId, screeningId)}/interview/plan`, { ...content, expectedVersion })).data
}

export async function activateInterviewDraft(campaignId: string, screeningId: string, draftRevisionId: string, expectedVersion: number) {
  return (await api.post<InterviewEnvelope>(`${base(campaignId, screeningId)}/interview/plan/activate`, { draftRevisionId, expectedVersion })).data
}

export async function revealInterviewContact(campaignId: string, screeningId: string) {
  return (await api.post<{ contact: InterviewContact }>(`${base(campaignId, screeningId)}/pii/reveal`, { reason: 'interview_contact' })).data.contact
}

export async function calculateInterviewCompensation(campaignId: string, screeningId: string, input: CompensationRequest, save: boolean) {
  const endpoint = save ? 'calculations' : 'calculate'
  return (await api.post<CompensationResult>(`${base(campaignId, screeningId)}/interview/compensation/${endpoint}`, input)).data
}

export async function getSavedInterviewCompensations(campaignId: string, screeningId: string) {
  return (await api.get<{ items: (CompensationResult & { createdAt: string; savedCalculationId: string })[] }>(`${base(campaignId, screeningId)}/interview/compensation/calculations`)).data
}

export async function exportInterview(campaignId: string, screeningId: string, input: { format: 'md' | 'pdf'; expectedVersion: number; includePii: boolean; calculationId?: string; questionsOnly?: boolean }) {
  const response = await api.post<Blob>(`${base(campaignId, screeningId)}/interview/export`, { ...input, reason: input.includePii ? 'interview_export' : undefined }, { responseType: 'blob' })
  const disposition = String(response.headers['content-disposition'] ?? '')
  const encodedFilename = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1]
  const filename = encodedFilename ? decodeURIComponent(encodedFilename) : /filename="([^"]+)"/.exec(disposition)?.[1] ?? `interview.${input.format}`
  const url = URL.createObjectURL(response.data)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
