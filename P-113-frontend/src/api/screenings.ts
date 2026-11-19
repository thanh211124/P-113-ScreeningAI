import type { AxiosProgressEvent } from 'axios'
import { api } from '@/api/client'
import type {
  AutoShortlistInput,
  AutoShortlistResponse,
  BatchUploadResponse,
  OriginalFileResponse,
  ScreeningDetail,
  ScreeningList,
  ScreeningListParams,
  ShortlistToggleInput,
} from '@/types/api'

const MULTIPART = { headers: { 'Content-Type': 'multipart/form-data' } }

export interface BatchUploadOptions {
  autoShortlist?: boolean
  minShortlistScore?: number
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

/** GET /api/campaigns/{campaignId}/screenings */
export async function getScreenings(campaignId: string, params: ScreeningListParams): Promise<ScreeningList> {
  const res = await api.get<ScreeningList>(`/campaigns/${campaignId}/screenings`, { params })
  return res.data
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
