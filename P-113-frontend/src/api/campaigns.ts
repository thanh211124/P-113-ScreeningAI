import { api } from '@/api/client'
import type {
  CampaignDetail,
  CampaignList,
  CampaignListParams,
  CreateCampaignInput,
  JDPreview,
  JDSource,
  ScoringModeInfo,
  UpdateCampaignInput,
} from '@/types/api'

// Client mặc định gửi JSON; với header đó axios sẽ tự đổi FormData thành JSON,
// nên mọi request có file phải đặt rõ multipart (axios tự thêm boundary).
const MULTIPART = { headers: { 'Content-Type': 'multipart/form-data' } }

function appendJD(form: FormData, jd: JDSource) {
  if (jd.file) form.append('jdFile', jd.file)
  else form.append('jdText', jd.text)
}

function appendIfPresent(form: FormData, key: string, value: string | undefined) {
  if (value && value.trim()) form.append(key, value.trim())
}

/** GET /api/campaigns/scoring-modes */
export async function getScoringModes(): Promise<ScoringModeInfo[]> {
  const res = await api.get<ScoringModeInfo[]>('/campaigns/scoring-modes')
  return res.data
}

/** POST /api/campaigns/jd/preview — đọc thử JD, không lưu. */
export async function previewJD(jd: JDSource): Promise<JDPreview> {
  const form = new FormData()
  appendJD(form, jd)
  const res = await api.post<JDPreview>('/campaigns/jd/preview', form, MULTIPART)
  return res.data
}

/** GET /api/campaigns */
export async function getCampaigns(params: CampaignListParams): Promise<CampaignList> {
  const res = await api.get<CampaignList>('/campaigns', { params })
  return res.data
}

/** GET /api/campaigns/{id} */
export async function getCampaign(id: string): Promise<CampaignDetail> {
  const res = await api.get<CampaignDetail>(`/campaigns/${id}`)
  return res.data
}

/** POST /api/campaigns (multipart) */
export async function createCampaign(input: CreateCampaignInput): Promise<CampaignDetail> {
  const form = new FormData()
  form.append('name', input.name.trim())
  form.append('scoringMode', input.scoringMode)
  appendIfPresent(form, 'description', input.description)
  appendIfPresent(form, 'department', input.department)
  appendIfPresent(form, 'startDate', input.startDate)
  appendIfPresent(form, 'endDate', input.endDate)
  appendJD(form, input.jd)
  const res = await api.post<CampaignDetail>('/campaigns', form, MULTIPART)
  return res.data
}

/** PATCH /api/campaigns/{id} */
export async function updateCampaign(id: string, input: UpdateCampaignInput): Promise<CampaignDetail> {
  const res = await api.patch<CampaignDetail>(`/campaigns/${id}`, input)
  return res.data
}

/** PUT /api/campaigns/{id}/jd (multipart) — thay JD và parse lại. */
export async function replaceCampaignJD(id: string, jd: JDSource): Promise<CampaignDetail> {
  const form = new FormData()
  appendJD(form, jd)
  const res = await api.put<CampaignDetail>(`/campaigns/${id}/jd`, form, MULTIPART)
  return res.data
}

/** DELETE /api/campaigns/{id} */
export async function deleteCampaign(id: string): Promise<void> {
  await api.delete(`/campaigns/${id}`)
}
