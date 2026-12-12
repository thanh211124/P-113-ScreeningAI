export type QuestionDifficulty = 'easy' | 'medium' | 'hard'
export type PlanDifficultyMode = 'progressive' | 'easy' | 'medium' | 'hard'

export interface InterviewQuestion {
  id?: string | null
  category: 'technical_depth' | 'missing_skill' | 'timeline_verification' | 'document_clarification' | 'project_probe' | 'compensation_expectation' | 'open_ended'
  difficulty?: QuestionDifficulty | null
  questionText: string
  rationale: string
  targetSkillOrGap: string
  contextCitation: string | null
  citationSource: 'cv' | 'jd' | 'none'
  evaluationRubric: { poor: string; acceptable: string; excellent: string }
  orderIndex: number
}

export interface InterviewGroundingSources {
  cvText: string
  jdText: string
  cvQuotes: string[]
  jdQuotes: string[]
}

export interface InterviewScreeningSummary {
  jobTitle: string
  department: string
  scoringMode: string
  overallScore: number | null
  rank: number | null
  matchedSkills: string[]
  missingSkills: string[]
  priorityGaps: string[]
  warnings: string[]
}

export interface InterviewContent {
  durationMinutes: number
  agenda: { title: string; durationMinutes: number }[]
  notes: string
  questions: InterviewQuestion[]
}

export interface InterviewRevision extends InterviewContent {
  revisionId: string
  revisionNumber: number
  source: string
  planId?: string
}

export interface InterviewEnvelope {
  screeningId: string
  maskedCode: string
  state: string
  activeVersion: number
  sourceChanged: boolean
  activePlan: InterviewRevision | null
  draft: InterviewRevision | null
  job: { id: string; state: string; attempts: number; errorCode: string | null } | null
  groundingSources?: InterviewGroundingSources | null
  screeningSummary?: InterviewScreeningSummary | null
}

export interface ManagerPreference {
  department: string
  priorityTopics: string[]
  interviewStyle: string
  evaluationFocus: string
  canEdit: boolean
}

export interface InterviewCandidate {
  screeningId: string
  maskedCode: string
  rank: number | null
  overallScore?: number | null
  activeVersion: number
  planStatus?: string
}

export interface InterviewContact {
  fullName: string
  email: string
  phone: string | null
  address: string | null
  linkedinUrl: string | null
  githubUrl: string | null
}

export interface CompensationRequest {
  direction: 'gross_to_net' | 'net_to_gross'
  amount: string
  insuranceSalary: string
  region: number
  dependents: number
  calculationDate: string
}

export interface CompensationResult {
  savedCalculationId?: string
  gross: string
  net: string
  pit: string
  deductions: string
  taxableIncome: string
  employeeInsurance: { social: string; health: string; unemployment: string; total: string }
  employerInsurance: { total: string }
  employerTotalCost: string
  budgetStatus: string
  budgetDelta: string | null
  policy: { id: string; version: string; effectiveFrom: string; effectiveUntil: string; sources: string[] }
  assumptions: string[]
}
