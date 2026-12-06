import { api } from '@/api/client'
import type {
  AICostSummary,
  AIUsageLogList,
  AdminOverview,
  AdminUserCreateInput,
  AdminUserItem,
  AdminUserList,
  AdminUserRole,
  AdminUserUpdateInput,
  OpenAIBillingConfigResult,
  OpenAIProjectKeyItem,
  RagReindexResult,
  RagSearchTestResult,
  RagTemplateCreateInput,
  RagTemplateDetail,
  RagTemplateList,
  RagTemplateUpdateInput,
} from '@/types/admin'

export async function getAdminOverview(): Promise<AdminOverview> {
  const { data } = await api.get<AdminOverview>('/admin/overview')
  return data
}

// -----------------------------------------------------------------------------
// User Management
// -----------------------------------------------------------------------------

export async function listAdminUsers(params: {
  q?: string
  role?: AdminUserRole | ''
  isActive?: boolean | ''
  page?: number
  size?: number
}): Promise<AdminUserList> {
  const query: Record<string, string | number | boolean> = {
    page: params.page ?? 1,
    size: params.size ?? 20,
  }
  if (params.q && params.q.trim()) query.q = params.q.trim()
  if (params.role) query.role = params.role
  if (typeof params.isActive === 'boolean') query.is_active = params.isActive

  const { data } = await api.get<AdminUserList>('/admin/users', { params: query })
  return data
}

export async function createAdminUser(input: AdminUserCreateInput): Promise<AdminUserItem> {
  const { data } = await api.post<AdminUserItem>('/admin/users', input)
  return data
}

export async function updateAdminUser(userId: string, input: AdminUserUpdateInput): Promise<AdminUserItem> {
  const { data } = await api.patch<AdminUserItem>(`/admin/users/${userId}`, input)
  return data
}

export async function resetAdminUserPassword(userId: string, newPassword: string): Promise<void> {
  await api.post(`/admin/users/${userId}/reset-password`, { newPassword })
}

// -----------------------------------------------------------------------------
// RAG & Document Management
// -----------------------------------------------------------------------------

export async function listRagTemplates(params?: {
  q?: string
  roleFamily?: string
  level?: string
}): Promise<RagTemplateList> {
  const query: Record<string, string> = {}
  if (params?.q?.trim()) query.q = params.q.trim()
  if (params?.roleFamily) query.role_family = params.roleFamily
  if (params?.level) query.level = params.level
  const { data } = await api.get<RagTemplateList>('/admin/rag/templates', { params: query })
  return data
}

export async function getRagTemplateDetail(templateId: string): Promise<RagTemplateDetail> {
  const { data } = await api.get<RagTemplateDetail>(`/admin/rag/templates/${templateId}`)
  return data
}

export async function createRagTemplate(input: RagTemplateCreateInput): Promise<RagTemplateDetail> {
  const { data } = await api.post<RagTemplateDetail>('/admin/rag/templates', input)
  return data
}

export async function uploadRagDocument(input: {
  file: File
  title: string
  roleFamily: string
  level: string
  domain: string
  summary?: string
  rubricNotes?: string
  mandatorySkills?: string
  computeEmbedding?: boolean
}): Promise<RagTemplateDetail> {
  const form = new FormData()
  form.append('file', input.file)
  form.append('title', input.title)
  form.append('role_family', input.roleFamily)
  form.append('level', input.level)
  form.append('domain', input.domain)
  form.append('summary', input.summary ?? '')
  form.append('rubric_notes', input.rubricNotes ?? '')
  form.append('mandatory_skills', input.mandatorySkills ?? '')
  form.append('compute_embedding', String(input.computeEmbedding ?? true))

  const { data } = await api.post<RagTemplateDetail>('/admin/rag/templates/upload', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

export async function updateRagTemplate(
  templateId: string,
  input: RagTemplateUpdateInput,
): Promise<RagTemplateDetail> {
  const { data } = await api.patch<RagTemplateDetail>(`/admin/rag/templates/${templateId}`, input)
  return data
}

export async function deleteRagTemplate(templateId: string): Promise<void> {
  await api.delete(`/admin/rag/templates/${templateId}`)
}

export async function reindexRagLibrary(input: {
  seedFromJson: boolean
  forceRecompute: boolean
}): Promise<RagReindexResult> {
  const { data } = await api.post<RagReindexResult>('/admin/rag/reindex', input)
  return data
}

export async function testRagSearch(input: {
  query: string
  roleFamily?: string
  level?: string
  topK?: number
}): Promise<RagSearchTestResult> {
  const { data } = await api.post<RagSearchTestResult>('/admin/rag/search-test', {
    query: input.query,
    roleFamily: input.roleFamily || null,
    level: input.level || null,
    topK: input.topK ?? 5,
  })
  return data
}

// -----------------------------------------------------------------------------
// AI Cost & Usage Analytics
// -----------------------------------------------------------------------------

export async function getAICostSummary(days = 30, refresh = false): Promise<AICostSummary> {
  const { data } = await api.get<AICostSummary>('/admin/ai-costs/summary', {
    params: { days, refresh },
  })
  return data
}

export async function listOpenAIProjectKeys(): Promise<OpenAIProjectKeyItem[]> {
  const { data } = await api.get<OpenAIProjectKeyItem[]>('/admin/ai-costs/openai-keys')
  return data
}

export async function saveOpenAIBillingConfig(input: {
  adminApiKey?: string
  projectId?: string
  apiKeyId?: string
  persistToEnv?: boolean
}): Promise<OpenAIBillingConfigResult> {
  const { data } = await api.post<OpenAIBillingConfigResult>('/admin/ai-costs/openai-billing-config', {
    adminApiKey: input.adminApiKey || null,
    projectId: input.projectId || null,
    apiKeyId: input.apiKeyId || 'auto',
    persistToEnv: input.persistToEnv ?? true,
  })
  return data
}

export async function listAIUsageLogs(params: {
  feature?: string
  model?: string
  status?: string
  days?: number
  page?: number
  size?: number
}): Promise<AIUsageLogList> {
  const query: Record<string, string | number> = {
    days: params.days ?? 30,
    page: params.page ?? 1,
    size: params.size ?? 25,
  }
  if (params.feature) query.feature = params.feature
  if (params.model) query.model = params.model
  if (params.status) query.status = params.status

  const { data } = await api.get<AIUsageLogList>('/admin/ai-costs/logs', { params: query })
  return data
}
