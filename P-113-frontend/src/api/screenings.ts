import type { AxiosProgressEvent } from 'axios'
import { api } from '@/api/client'
import type {
  AutoShortlistInput,
  AutoShortlistResponse,
  BatchContextMode,
  BatchUploadResponse,
  BulkFinalDecisionInput,
  BulkHITLResponse,
  BulkProposeInput,
  CertificateLinkUrlsResponse,
  DraftOverrideInput,
  ExtractionBatchStatusResponse,
  FinalDecisionInput,
  HITLReviewItem,
  OriginalFileResponse,
  OverrideDecisionInput,
  PassedCVList,
  ProposeReviewInput,
  ScreeningDetail,
  ScreeningList,
  ScreeningListParams,
  ShortlistToggleInput,
} from '@/types/api'

const MULTIPART = { headers: { 'Content-Type': 'multipart/form-data' } }

export interface BatchUploadOptions {
  autoShortlist?: boolean
  minShortlistScore?: number
  batchContext?: string
  batchContextMode?: BatchContextMode
  onUploadProgress?: (percent: number) => void
}

/** POST /api/campaigns/{campaignId}/resumes/batch */
export async function uploadResumesBatch(
  campaignId: string,
  files: File[],
  options: BatchUploadOptions = {},
): Promise<BatchUploadResponse> {
  const form = new FormData()
  for (const file of files) {
    form.append('files', file)
  }
  const trimmedContext = options.batchContext?.trim()
  if (trimmedContext) {
    form.append('batchContext', trimmedContext)
    form.append('batchContextMode', options.batchContextMode ?? 'prefer')
  }
  const params: Record<string, unknown> = {}
  if (options.autoShortlist !== undefined) params.autoShortlist = options.autoShortlist
  if (options.minShortlistScore !== undefined) params.minShortlistScore = options.minShortlistScore

  const res = await api.post<BatchUploadResponse>(`/campaigns/${campaignId}/resumes/batch`, form, {
    ...MULTIPART,
    params,
    onUploadProgress: (event: AxiosProgressEvent) => {
      if (!options.onUploadProgress || !event.total) return
      const pct = Math.min(100, Math.round((event.loaded * 100) / event.total))
      options.onUploadProgress(pct)
    },
  })
  return res.data
}

/** GET /api/campaigns/{campaignId}/resumes/batches/{batchId} */
export async function getExtractionBatchStatus(
  campaignId: string,
  batchId: string,
): Promise<ExtractionBatchStatusResponse> {
  const res = await api.get<ExtractionBatchStatusResponse>(`/campaigns/${campaignId}/resumes/batches/${batchId}`)
  return res.data
}

/** GET /api/campaigns/{campaignId}/resumes/batches */
export async function listExtractionBatches(
  campaignId: string,
  limit = 5,
): Promise<ExtractionBatchStatusResponse[]> {
  const res = await api.get<ExtractionBatchStatusResponse[]>(`/campaigns/${campaignId}/resumes/batches`, {
    params: { limit },
  })
  return res.data
}

/** GET /api/campaigns/{campaignId}/screenings */
export async function getScreenings(campaignId: string, params: ScreeningListParams): Promise<ScreeningList> {
  const res = await api.get<ScreeningList>(`/campaigns/${campaignId}/screenings`, { params })
  return res.data
}

/** GET /api/campaigns/{campaignId}/screenings/passed-cv — Danh sách ứng viên Pass vòng CV chuẩn bị sinh câu hỏi phỏng vấn */
export async function getPassedCVCandidates(campaignId: string): Promise<PassedCVList> {
  const res = await api.get<PassedCVList>(`/campaigns/${campaignId}/screenings/passed-cv`)
  return res.data
}

/** GET /api/campaigns/{campaignId}/screenings/export */
export async function exportScreeningsFile(
  campaignId: string,
  params: Omit<ScreeningListParams, 'page' | 'size'> & {
    format: 'csv' | 'xlsx'
    blindMode?: boolean
  },
): Promise<{ blob: Blob; filename: string }> {
  const res = await api.get<Blob>(`/campaigns/${campaignId}/screenings/export`, {
    params,
    responseType: 'blob',
  })
  const disposition = String(res.headers['content-disposition'] ?? '')
  const match = disposition.match(/filename="?([^"]+)"?/i)
  const fallbackName = `shortlist_${campaignId.slice(0, 8)}.${params.format}`
  return { blob: res.data, filename: match?.[1] ?? fallbackName }
}

/** GET /api/campaigns/{campaignId}/screenings/{screeningId} */
export async function getScreeningDetail(
  campaignId: string,
  screeningId: string,
  includePii = false,
): Promise<ScreeningDetail> {
  const res = await api.get<ScreeningDetail>(`/campaigns/${campaignId}/screenings/${screeningId}`, {
    params: includePii ? { includePii: true } : undefined,
  })
  return res.data
}

/** GET /api/campaigns/{campaignId}/screenings/{screeningId}/hitl-history */
export async function getScreeningHitlHistory(
  campaignId: string,
  screeningId: string,
): Promise<HITLReviewItem[]> {
  const res = await api.get<HITLReviewItem[]>(`/campaigns/${campaignId}/screenings/${screeningId}/hitl-history`)
  return res.data
}

/** POST /api/campaigns/{campaignId}/screenings/{screeningId}/shortlist */
export async function toggleShortlist(
  campaignId: string,
  screeningId: string,
  input: ShortlistToggleInput = {},
): Promise<ScreeningDetail> {
  const res = await api.post<ScreeningDetail>(`/campaigns/${campaignId}/screenings/${screeningId}/shortlist`, input)
  return res.data
}

/** POST /api/campaigns/{campaignId}/screenings/auto-shortlist */
export async function runAutoShortlist(
  campaignId: string,
  input: AutoShortlistInput = {},
): Promise<AutoShortlistResponse> {
  const res = await api.post<AutoShortlistResponse>(`/campaigns/${campaignId}/screenings/auto-shortlist`, input)
  return res.data
}

/** GET /api/campaigns/{campaignId}/screenings/{screeningId}/original-file */
export async function getOriginalResumeFile(
  campaignId: string,
  screeningId: string,
  s3Key?: string | null,
  expiresIn = 3600,
): Promise<OriginalFileResponse> {
  const res = await api.get<OriginalFileResponse>(`/campaigns/${campaignId}/screenings/${screeningId}/original-file`, {
    params: s3Key ? { s3Key, expiresIn } : { expiresIn },
  })
  return res.data
}

/** GET /api/campaigns/{campaignId}/screenings/{screeningId}/certificate-links — chỉ sau FINAL_SHORTLISTED (ghi audit). */
export async function getCertificateLinks(campaignId: string, screeningId: string): Promise<CertificateLinkUrlsResponse> {
  const res = await api.get<CertificateLinkUrlsResponse>(
    `/campaigns/${campaignId}/screenings/${screeningId}/certificate-links`,
  )
  return res.data
}

/** UC-06 (US-17): POST /api/campaigns/{campaignId}/screenings/{screeningId}/propose */
export async function proposeScreeningReview(
  campaignId: string,
  screeningId: string,
  input: ProposeReviewInput,
): Promise<ScreeningDetail> {
  const res = await api.post<ScreeningDetail>(`/campaigns/${campaignId}/screenings/${screeningId}/propose`, input)
  return res.data
}

/** UC-06 (US-17): POST /api/campaigns/{campaignId}/screenings/bulk-propose */
export async function bulkProposeScreenings(
  campaignId: string,
  input: BulkProposeInput,
): Promise<BulkHITLResponse> {
  const res = await api.post<BulkHITLResponse>(`/campaigns/${campaignId}/screenings/bulk-propose`, input)
  return res.data
}

/** UC-07 (US-17): POST /api/campaigns/{campaignId}/screenings/{screeningId}/override-draft */
export async function submitDraftOverride(
  campaignId: string,
  screeningId: string,
  input: DraftOverrideInput,
): Promise<ScreeningDetail> {
  const res = await api.post<ScreeningDetail>(
    `/campaigns/${campaignId}/screenings/${screeningId}/override-draft`,
    input,
  )
  return res.data
}

/** UC-07 (US-17): DELETE /api/campaigns/{campaignId}/screenings/{screeningId}/override-draft */
export async function withdrawDraftOverride(
  campaignId: string,
  screeningId: string,
): Promise<ScreeningDetail> {
  const res = await api.delete<ScreeningDetail>(
    `/campaigns/${campaignId}/screenings/${screeningId}/override-draft`,
  )
  return res.data
}

/** UC-12 (US-18): POST /api/campaigns/{campaignId}/screenings/{screeningId}/override-decision */
export async function decideDraftOverride(
  campaignId: string,
  screeningId: string,
  input: OverrideDecisionInput,
): Promise<ScreeningDetail> {
  const res = await api.post<ScreeningDetail>(
    `/campaigns/${campaignId}/screenings/${screeningId}/override-decision`,
    input,
  )
  return res.data
}

/** UC-13 (US-18): POST /api/campaigns/{campaignId}/screenings/{screeningId}/final-decision */
export async function submitFinalDecision(
  campaignId: string,
  screeningId: string,
  input: FinalDecisionInput,
): Promise<ScreeningDetail> {
  const res = await api.post<ScreeningDetail>(
    `/campaigns/${campaignId}/screenings/${screeningId}/final-decision`,
    input,
  )
  return res.data
}

/** UC-13 (US-18): POST /api/campaigns/{campaignId}/screenings/bulk-final-decision */
export async function bulkFinalDecisionScreenings(
  campaignId: string,
  input: BulkFinalDecisionInput,
): Promise<BulkHITLResponse> {
  const res = await api.post<BulkHITLResponse>(`/campaigns/${campaignId}/screenings/bulk-final-decision`, input)
  return res.data
}
