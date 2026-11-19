import type { UserRole } from '@/constants/roles'

export interface ApiError {
  status: number
  code: string
  message: string
  fieldErrors?: Record<string, string>
}

export interface ApiErrorResponse {
  code?: string
  message?: string
  fieldErrors?: Record<string, string>
  fields?: Record<string, string>
}

// ----------------------------------------------------------------------------
// UC-02 — Đợt tuyển dụng & JD (khớp src/models/campaign_schemas.py)
// Mỗi đợt = 1 dòng job_descriptions; status = job_status_enum của DB.
// ----------------------------------------------------------------------------

export type ScoringMode = 'experienced' | 'ojt'
export type CampaignStatus = 'draft' | 'published' | 'closed' | 'archived'
export type JDSourceType = 'pdf' | 'docx' | 'text'
export type JobLevel = 'intern' | 'junior' | 'mid' | 'senior' | 'lead' | 'manager'
export type EmploymentType = 'full_time' | 'part_time' | 'contract' | 'remote'

export interface ScoringWeights {
  skill_weight: number
  experience_weight: number
  education_weight: number
  domain_weight: number
}

export interface ScoringModeInfo {
  mode: ScoringMode
  label: string
  description: string
  weights: ScoringWeights
  experienceIsHardFilter: boolean
  focus: string[]
}

export interface Certificate {
  name: string
  minScore: number | null
  isMandatory: boolean
  evidence: string | null
}

export interface DomainKnowledge {
  name: string
  isMandatory: boolean
  evidence: string | null
}

export interface ParsedJD {
  title: string | null
  department: string | null
  location: string | null
  level: JobLevel | null
  employmentType: EmploymentType
  experienceYearsMin: number | null
  experienceYearsMax: number | null
  minSalary: number | null
  maxSalary: number | null
  currency: string
  educationLevel: string | null
  mandatorySkills: string[]
  preferredSkills: string[]
  responsibilities: string[]
  requirements: string[]
  niceToHave: string[]
  benefits: string[]
  warnings: string[]
  // Nhóm "Kinh nghiệm & Dự án" và "Học vấn & Chứng chỉ" — tiêu chí chấm Vòng 1
  experienceField: string | null
  projectRequirements: string[]
  majors: string[]
  minGpa: number | null
  gpaScale: number | null
  certificates: Certificate[]
  domainKnowledge: DomainKnowledge[]
  /** Chỉ có khi AI bóc tách (parser = 'llm_hybrid_v*'). */
  summary: string | null
  domain: string | null
  /** Tên kỹ năng → câu trích nguyên văn trong JD làm căn cứ. */
  skillEvidence: Record<string, string>
  parser: string | null
  aiModel: string | null
}

export interface JDPreview {
  sourceType: JDSourceType
  filename: string | null
  textLength: number
  rawText: string
  parsed: ParsedJD
}

export interface JobDescription extends Omit<ParsedJD, 'level' | 'experienceYearsMin' | 'title' | 'department'> {
  id: string
  code: string
  title: string
  department: string
  level: JobLevel
  experienceYearsMin: number
  rawText: string
  weights: ScoringWeights
  experienceIsHardFilter: boolean
  editedByRecruiter: boolean
}

export interface CampaignSummary {
  id: string
  code: string
  name: string
  department: string
  scoringMode: ScoringMode
  status: CampaignStatus
  startDate: string | null
  endDate: string | null
  jdSourceType: JDSourceType
  jdSourceFilename: string | null
  mandatorySkillCount: number
  createdById: string | null
  createdByName: string | null
  createdAt: string
  updatedAt: string
}

export interface CampaignDetail extends CampaignSummary {
  description: string | null
  screeningCount: number
  isLocked: boolean
  job: JobDescription
}

export interface CampaignList {
  items: CampaignSummary[]
  total: number
  page: number
  size: number
}

export interface CampaignListParams {
  status?: CampaignStatus
  scoringMode?: ScoringMode
  q?: string
  page?: number
  size?: number
}

/** Nguồn JD: đúng 1 trong 2 — file hoặc text dán vào. */
export type JDSource = { file: File; text?: never } | { text: string; file?: never }

export interface CreateCampaignInput {
  name: string
  scoringMode: ScoringMode
  description?: string
  department?: string
  startDate?: string
  endDate?: string
  jd: JDSource
}

export interface JDCriteriaUpdate {
  title?: string
  department?: string
  location?: string | null
  level?: JobLevel
  employmentType?: EmploymentType
  experienceYearsMin?: number
  experienceYearsMax?: number | null
  educationLevel?: string | null
  summary?: string | null
  domain?: string | null
  experienceField?: string | null
  projectRequirements?: string[]
  majors?: string[]
  minGpa?: number | null
  gpaScale?: number | null
  certificates?: Omit<Certificate, 'evidence'>[]
  domainKnowledge?: Omit<DomainKnowledge, 'evidence'>[]
  minSalary?: number | null
  maxSalary?: number | null
  currency?: string
  mandatorySkills?: string[]
  preferredSkills?: string[]
  responsibilities?: string[]
  requirements?: string[]
  niceToHave?: string[]
  benefits?: string[]
}

export interface UpdateCampaignInput {
  name?: string
  description?: string | null
  scoringMode?: ScoringMode
  status?: CampaignStatus
  department?: string
  startDate?: string | null
  endDate?: string | null
  jd?: JDCriteriaUpdate
}

export interface CurrentUser {
  id: string | number
  fullName: string
  email: string
  avatarUrl?: string | null
  role: UserRole
  department?: string | null
  createdAt: string
  updatedAt?: string
}
