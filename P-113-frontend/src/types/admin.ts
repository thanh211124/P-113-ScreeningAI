export interface AdminOverview {
  totalUsers: number
  activeUsers: number
  inactiveUsers: number
  usersByRole: Record<string, number>
  totalCampaigns: number
  totalResumes: number
  totalScreenings: number
  totalRagTemplates: number
  embeddedRagTemplates: number
  aiCost30dUsd: number
  aiCostAllTimeUsd: number
  aiTokens30d: number
  aiCalls30d: number
  monthlyBudgetUsd: number
  budgetUsagePct: number
  allowPublicRegistration: boolean
  billingSource?: 'openai_org_api' | 'local_telemetry'
  openaiAdminSynced?: boolean
  trackedApiKeyName?: string | null
}

export type AdminUserRole = 'admin' | 'hr_manager' | 'recruiter'

export interface AdminUserItem {
  id: string
  email: string
  fullName: string
  role: AdminUserRole
  department: string | null
  isActive: boolean
  isVerified: boolean
  campaignsCount: number
  activeCampaignsCount: number
  reviewsCount: number
  createdAt: string
  updatedAt: string
}

export interface AdminUserList {
  items: AdminUserItem[]
  total: number
  page: number
  size: number
}

export interface AdminUserCreateInput {
  fullName: string
  email: string
  password: string
  role: AdminUserRole
  department?: string | null
  isActive?: boolean
}

export interface AdminUserUpdateInput {
  fullName?: string
  role?: AdminUserRole
  department?: string | null
  isActive?: boolean
}

export interface RagTemplateSummary {
  id: string
  slug: string
  title: string
  roleFamily: string
  level: string
  domain: string
  summary: string
  hasEmbedding: boolean
  embeddingModel: string | null
  embeddingDim: number
  mandatorySkillsCount: number
  createdAt: string
  updatedAt: string
}

export interface RagTemplateDetail extends RagTemplateSummary {
  contentText: string
  structuredCriteria: Record<string, unknown>
  rubricNotes: string
}

export interface RagTemplateList {
  items: RagTemplateSummary[]
  total: number
  embeddedTotal: number
  roleFamilies: string[]
  levels: string[]
  embeddingModelConfig: string
}

export interface RagTemplateCreateInput {
  slug?: string
  title: string
  roleFamily: string
  level: string
  domain: string
  summary: string
  contentText: string
  structuredCriteria?: Record<string, unknown>
  rubricNotes?: string
  computeEmbedding?: boolean
}

export interface RagTemplateUpdateInput {
  title?: string
  roleFamily?: string
  level?: string
  domain?: string
  summary?: string
  contentText?: string
  structuredCriteria?: Record<string, unknown>
  rubricNotes?: string
  recomputeEmbedding?: boolean
}

export interface RagReindexResult {
  seeded: number
  reindexed: number
  totalTemplates: number
  embeddedTemplates: number
}

export interface RagSearchMatch {
  slug: string
  title: string
  roleFamily: string
  level: string
  domain: string
  summary: string
  similarity: number
  retrievalMode: string
  mandatorySkills: string[]
  rubricNotes: string
}

export interface RagSearchTestResult {
  matches: RagSearchMatch[]
  totalSearched: number
}

export interface AICostDailyPoint {
  date: string
  costUsd: number
  tokens: number
  calls: number
}

export interface AICostFeatureBreakdown {
  feature: string
  label: string
  costUsd: number
  tokens: number
  calls: number
  sharePct: number
}

export interface AICostModelBreakdown {
  model: string
  costUsd: number
  promptTokens: number
  completionTokens: number
  totalTokens: number
  calls: number
}

export interface AICostCampaignItem {
  campaignId: string
  campaignTitle: string
  department: string | null
  costUsd: number
  tokens: number
  calls: number
}

export interface ModelPricingItem {
  model: string
  inputPer1mUsd: number
  outputPer1mUsd: number
}

export interface AICostSummary {
  days: number
  totalCostUsd: number
  totalTokens: number
  promptTokens: number
  completionTokens: number
  totalCalls: number
  avgCostPerCallUsd: number
  monthlyBudgetUsd: number
  budgetUsagePct: number
  historicalResumeCostUsd: number
  historicalResumeTokens: number
  allTimeCostUsd: number
  billingSource: 'openai_org_api' | 'local_telemetry'
  openaiAdminConfigured: boolean
  openaiAdminSynced: boolean
  openaiKeyHint: string | null
  openaiSyncError: string | null
  trackedApiKeyId: string | null
  trackedApiKeyName: string | null
  currentMonthCostUsd: number
  dailySeries: AICostDailyPoint[]
  byFeature: AICostFeatureBreakdown[]
  byModel: AICostModelBreakdown[]
  topCampaigns: AICostCampaignItem[]
  pricingTable: ModelPricingItem[]
}

export interface AIUsageLogItem {
  id: string
  feature: string
  featureLabel: string
  provider: string
  model: string
  promptTokens: number
  completionTokens: number
  totalTokens: number
  estimatedCostUsd: number
  latencyMs: number | null
  status: string
  errorCode: string | null
  campaignId: string | null
  userId: string | null
  referenceId: string | null
  createdAt: string
}

export interface AIUsageLogList {
  items: AIUsageLogItem[]
  total: number
  page: number
  size: number
}

export interface OpenAIBillingConfigResult {
  configured: boolean
  synced: boolean
  keyHint: string | null
  trackedApiKeyId: string | null
  trackedApiKeyName: string | null
  totalCost30dUsd: number
  allTimeCostUsd: number
  errorMessage: string | null
}

export interface OpenAIProjectKeyItem {
  keyId: string
  name: string
  redactedValue: string
  projectId: string
  projectName: string
  matchesAppKey: boolean
}
