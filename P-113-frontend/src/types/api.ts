import type { UserRole } from '@/constants/roles'

export interface ApiError {
  status: number
  code: string
  message: string
  field?: string
  requestId?: string
  fieldErrors?: Record<string, string>
}

export interface ApiErrorResponse {
  code?: string
  message?: string
  field?: string
  request_id?: string
  requestId?: string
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
  /** Recruiter chấp nhận chứng chỉ đã quá hạn (vd IELTS > 2 năm) khi đối chiếu CV. */
  acceptExpired?: boolean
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

// --- Batch CV Screening, Blind Shortlist & HITL Maker-Checker (Flow 5: US-15..US-18) ---

export type AIVerdict = 'strong_match' | 'potential_match' | 'not_fit' | 'uncertain'

export type ScreeningStage =
  | 'new'
  | 'screened'
  | 'shortlisted'
  | 'rejected'
  | 'interview_scheduled'
  | 'hired'

export type HITLStatus =
  | 'pending_review'
  | 'proposed_shortlist'
  | 'proposed_reject'
  | 'final_shortlisted'
  | 'final_rejected'
  | 'returned_to_pending'

export type ProposeAction = 'PROPOSE_SHORTLIST' | 'PROPOSE_REJECT'
export type FinalGateDecision = 'FINAL_SHORTLISTED' | 'FINAL_REJECTED' | 'RETURN_TO_PENDING'
export type OverrideDecision = 'approve' | 'reject'

export type ScreeningSortBy =
  | 'rank'
  | 'overall_score'
  | 'skill_score'
  | 'experience_score'
  | 'education_score'
  | 'created_at'

export type ScreeningFlagFilter =
  | 'any'
  | 'date_overlap'
  | 'employment_gap'
  | 'salary_exceeded'
  | 'knockout_failed'
  | 'pending_override'
  | 'certificate_issue'

export type HITLQueueFilter = 'awaiting_checker' | 'awaiting_maker' | 'finalized'

export interface PillarScores {
  skillScore: number
  experienceScore: number
  educationScore: number
  domainScore: number
  overallScore: number
}

export interface HITLProposal {
  action: ProposeAction | string
  proposedById?: string | null
  proposedByName?: string | null
  proposedAt?: string | null
  reason?: string | null
}

export interface DraftOverride {
  status: 'pending' | 'approved' | 'rejected'
  requestedById?: string | null
  requestedByName?: string | null
  requestedAt?: string | null
  originalScores: PillarScores
  proposedScores: PillarScores
  reason: string
  decidedById?: string | null
  decidedByName?: string | null
  decidedAt?: string | null
  decisionNotes?: string | null
}

export interface HITLFinalDecision {
  decision: FinalGateDecision | string
  decidedById?: string | null
  decidedByName?: string | null
  decidedAt?: string | null
  reason?: string | null
}

export interface HITLReviewItem {
  id: string
  screeningId: string
  reviewerId: string
  reviewerName: string
  reviewerRole: string
  action: string
  previousStage: string
  newStage: string
  originalScore: number
  adjustedScore?: number | null
  feedbackReason: string
  createdAt: string
}

export interface WorkInterval {
  startYear: number
  startMonth: number
  endYear: number
  endMonth: number
  isCurrent: boolean
  rawLabel: string
}

export interface CVParsedSummary {
  currentTitle?: string | null
  totalExperienceYears: number
  highestEducation?: string | null
  skills: string[]
  expectedSalary?: number | null
  salaryCurrency: string
  dateOverlapDetected: boolean
  dateOverlapMonths: number
  employmentGapDetected: boolean
  maxEmploymentGapYears: number
  workTimeline: WorkInterval[]
}

export interface RAGReference {
  slug: string
  title: string
  roleFamily: string
  level: string
  domain: string
  similarity: number
  retrievalMode: string
  mandatorySkills: string[]
  rubricNotes: string
}

export interface AgentTraceStep {
  node: string
  status: string
  detail: string
  durationMs: number
}

export type BatchContextMode = 'prefer' | 'strict'
export type BatchContextStatus = 'matched' | 'unmatched' | 'unverified' | 'skipped'

export interface ScoreBreakdown {
  evaluationEngine: string
  orchestrator?: string | null
  skillScore: number
  experienceScore: number
  educationScore: number
  domainScore: number
  overallScore: number
  deterministicScore: number
  semanticScore: number
  scoringMode: string
  weightsUsed: Record<string, number>
  matchedMandatorySkills: string[]
  missingMandatorySkills: string[]
  matchedPreferredSkills: string[]
  evidenceQuotes: string[]
  verifiedEvidenceQuotes?: string[]
  unverifiedEvidenceQuotes?: string[]
  prunedEvidenceCount?: number
  xaiWarnings?: string[]
  ragReferences?: RAGReference[]
  agentTrace?: AgentTraceStep[]
  scoreOverridden?: boolean
  originalAiScores?: PillarScores | null
  batchContext?: string | null
  batchContextMode?: BatchContextMode | null
  batchContextStatus?: BatchContextStatus | null
  batchContextMatch?: boolean | null
  batchContextNote?: string | null
}

export interface ScreeningFlags {
  knockoutPassed: boolean
  knockoutReasons: string[]
  dateOverlapDetected: boolean
  dateOverlapMonths: number
  employmentGapDetected: boolean
  maxEmploymentGapYears: number
  salaryExpectationExceeded: boolean
  missingMandatorySkills: string[]
  anomalies: string[]
  certificateIssue?: boolean
  certificateRequirements?: CertificateRequirements | null
  batchContextApplied?: boolean
  batchContextMode?: BatchContextMode | null
  batchContextStatus?: BatchContextStatus | null
  batchContextPassed?: boolean
}

export type CertificateRequirementStatus = 'met' | 'needs_review' | 'score_below' | 'mentioned_in_cv' | 'missing'

export interface CertificateRequirementItem {
  name: string
  minScore?: number | null
  isMandatory: boolean
  acceptExpired?: boolean
  alternativeGroup?: number | null
  status: CertificateRequirementStatus
  attachmentIndex?: number | null
  evidence?: 'attachment' | 'link' | 'cv_mention' | 'none'
  note: string
}

/** Link chứng chỉ trong CV — không kèm URL (URL chứa PII, lấy qua getCertificateLinks sau Shortlist). */
export interface CertificateLink {
  index: number
  host?: string | null
  platform?: string | null
  isKnownPlatform: boolean
  isSuspicious: boolean
  imitates?: string | null
  source: string
  context: string
  certType?: string | null
}

export interface CvCertificateMention {
  index: number
  certType: string
  line: string
  score?: number | null
  issueDate?: string | null
  datePrecision?: string | null
  expiryDate?: string | null
  expiryInferred: boolean
  isExpired: boolean
  hasLink: boolean
  superseded: boolean
}

export interface CertificateLinkUrl {
  index: number
  url: string
  platform?: string | null
  isSuspicious: boolean
}

export interface CertificateLinkUrlsResponse {
  items: CertificateLinkUrl[]
}

export interface CertificateRequirements {
  items: CertificateRequirementItem[]
  mandatoryUnmet: string[]
}

export type CertificateCheckStatus = 'verified' | 'unconfirmed' | 'name_mismatch' | 'unreadable'

export interface CertificateCheck {
  index: number
  status: CertificateCheckStatus
  reasons: string[]
  identifiersMatched: string[]
  holderNameFound: boolean
  certType?: string | null
  score?: number | null
  issueDate?: string | null
  expiryDate?: string | null
  expiryInferred: boolean
  isExpired: boolean
  credentialIdMasked?: string | null
  hasVerificationLink: boolean
  verifyHint?: string | null
  usedForScoring: boolean
}

export interface CandidatePII {
  fullName: string
  email: string
  phone?: string | null
  address?: string | null
  linkedinUrl?: string | null
  githubUrl?: string | null
}

export interface ResumeAttachment {
  id?: string | null
  fileName: string
  s3Key: string
  fileSize: number
  mimeType: string
  fileHash?: string | null
  matchMethod: string
  matchConfidence: number
  verification?: CertificateCheck | null
}

export interface ScreeningSummary {
  id: string
  jobId: string
  candidateId: string
  resumeId: string
  maskedCode: string
  originalFilename: string
  stage: ScreeningStage
  rankPosition?: number | null
  knockoutPassed: boolean
  knockoutReasons: string[]
  skillScore: number
  experienceScore: number
  educationScore: number
  domainScore: number
  overallScore: number
  verdict: AIVerdict
  isShortlisted: boolean
  isRejected: boolean
  hasAnomalies: boolean
  warningFlags: string[]
  attachmentCount: number
  hitlStatus: HITLStatus
  hitlVersion?: number
  hasPendingOverride: boolean
  proposedScore?: number | null
  isScoreOverridden: boolean
  proposedByName?: string | null
  proposalReason?: string | null
  finalDecidedByName?: string | null
  finalReason?: string | null
  returnedFeedback?: string | null
  currentTitle?: string | null
  totalExperienceYears: number
  highestEducation?: string | null
  matchedMandatorySkills: string[]
  missingMandatorySkills: string[]
  matchedPreferredSkills: string[]
  evidenceQuoteCount: number
  candidatePii?: CandidatePII | null
  emailDraftStatus?: 'draft' | 'sending' | 'sent' | 'failed' | 'unknown' | null
  emailDraftId?: string | null
  interviewStartUtc?: string | null
  interviewTz?: string | null
  batchContextStatus?: BatchContextStatus | null
  batchContextMode?: BatchContextMode | null
  batchContextNote?: string | null
  createdAt: string
  updatedAt: string
}

export interface ScreeningDetail extends ScreeningSummary {
  deterministicScore: number
  semanticScore: number
  confidenceScore: number
  aiRationale: string
  scoreBreakdown: ScoreBreakdown
  flags: ScreeningFlags
  anonymizedText: string
  s3Key?: string | null
  attachments: ResumeAttachment[]
  certificateLinks?: CertificateLink[]
  certificateMentions?: CvCertificateMention[]
  certificateReferenceDate?: string | null
  parsedCv: CVParsedSummary
  reviewerNotes?: string | null
  reviewedById?: string | null
  reviewedAt?: string | null
  proposal?: HITLProposal | null
  draftOverride?: DraftOverride | null
  finalDecision?: HITLFinalDecision | null
  hitlHistory: HITLReviewItem[]
}

export interface ScreeningList {
  items: ScreeningSummary[]
  total: number
  totalCount: number
  page: number
  size: number
  shortlistedCount: number
  strongMatchCount: number
  potentialMatchCount: number
  notFitCount: number
  pendingReviewCount: number
  proposedShortlistCount: number
  proposedRejectCount: number
  awaitingCheckerCount: number
  pendingOverrideCount: number
  finalShortlistedCount: number
  finalRejectedCount: number
  returnedCount: number
  anomalyCount: number
}

export interface InterviewFocusPoint {
  kind: 'missing_skill' | 'anomaly' | 'strength_probe'
  topic: string
  detail: string
}

export interface PassedCVCandidate {
  screeningId: string
  candidateId: string
  resumeId: string
  rankPosition?: number | null
  maskedCode: string
  candidatePii: CandidatePII
  overallScore: number
  skillScore: number
  experienceScore: number
  educationScore: number
  domainScore: number
  verdict: AIVerdict
  isScoreOverridden: boolean
  currentTitle?: string | null
  totalExperienceYears: number
  highestEducation?: string | null
  matchedMandatorySkills: string[]
  missingMandatorySkills: string[]
  matchedPreferredSkills: string[]
  warningFlags: string[]
  anomalies: string[]
  evidenceQuotes: string[]
  aiRationale: string
  finalDecidedByName?: string | null
  finalReason?: string | null
  interviewFocusPoints: InterviewFocusPoint[]
}

export interface PassedCVList {
  jobId: string
  jobCode: string
  jobTitle: string
  totalScreened: number
  passedCount: number
  items: PassedCVCandidate[]
}

export interface ScreeningListParams {
  verdict?: AIVerdict
  isShortlisted?: boolean
  knockoutPassed?: boolean
  minScore?: number
  maxScore?: number
  hitlStatus?: HITLStatus
  hitlQueue?: HITLQueueFilter
  hasAnomalies?: boolean
  flagType?: ScreeningFlagFilter
  hasPendingOverride?: boolean
  batchContextStatus?: Exclude<BatchContextStatus, 'skipped'>
  blindMode?: boolean
  sortBy?: ScreeningSortBy
  sortOrder?: 'asc' | 'desc'
  q?: string
  page?: number
  size?: number
}

export interface ProposeReviewInput {
  action: ProposeAction
  reason?: string
  expectedVersion?: number
}

export interface BulkProposeInput {
  screeningIds: string[]
  action: ProposeAction
  reason?: string
}

export interface DraftOverrideInput {
  skillScore: number
  experienceScore: number
  educationScore: number
  domainScore: number
  reason: string
  expectedVersion?: number
}

export interface OverrideDecisionInput {
  decision: OverrideDecision
  notes?: string
  expectedVersion?: number
}

export interface FinalDecisionInput {
  decision: FinalGateDecision
  reason?: string
  expectedVersion?: number
}

export interface BulkFinalDecisionInput {
  screeningIds: string[]
  decision: FinalGateDecision
  reason?: string
}

export interface BulkHITLItemResult {
  screeningId: string
  maskedCode?: string | null
  status: 'updated' | 'failed'
  hitlStatus?: HITLStatus | null
  errorCode?: string | null
  errorMessage?: string | null
}

export interface BulkHITLResponse {
  jobId: string
  processedCount: number
  failedCount: number
  results: BulkHITLItemResult[]
}

export type ExtractionItemStatus = 'queued' | 'processing' | 'processed' | 'duplicate' | 'failed'
export type ExtractionBatchState = 'uploading' | 'queued' | 'processing' | 'completed' | 'completed_with_errors' | 'failed'

export interface BatchUploadItemResult {
  id?: string | null
  filename: string
  status: ExtractionItemStatus
  stageLabel?: string | null
  screeningId?: string | null
  maskedCode?: string | null
  overallScore?: number | null
  verdict?: AIVerdict | null
  knockoutPassed?: boolean | null
  isShortlisted?: boolean | null
  attachmentCount?: number
  errorCode?: string | null
  errorMessage?: string | null
}

export interface BatchUploadResponse {
  batchId: string
  jobId: string
  status: Exclude<ExtractionBatchState, 'uploading'>
  totalFiles: number
  queuedCount: number
  processingCount: number
  processedCount: number
  duplicateCount: number
  failedCount: number
  autoShortlistedCount: number
  progressPercent: number
  batchContext?: string | null
  batchContextMode?: BatchContextMode
  results: BatchUploadItemResult[]
}

export interface ExtractionBatchStatusResponse {
  batchId: string
  jobId: string
  campaignTitle: string
  status: Exclude<ExtractionBatchState, 'uploading'>
  totalFiles: number
  queuedCount: number
  processingCount: number
  processedCount: number
  duplicateCount: number
  failedCount: number
  autoShortlistedCount: number
  progressPercent: number
  batchContext?: string | null
  batchContextMode?: BatchContextMode
  items: BatchUploadItemResult[]
  createdAt: string
  updatedAt: string
}

export interface ShortlistToggleInput {
  isShortlisted?: boolean
  reviewerNotes?: string
}

export interface AutoShortlistInput {
  topN?: number
  minScore?: number
}

export interface AutoShortlistResponse {
  jobId: string
  shortlistedCount: number
  topN?: number | null
  minScore: number
}

export interface OriginalFileResponse {
  downloadUrl: string
  s3Key: string
  fileName: string
  mimeType: string
  expiresIn: number
  isRedacted?: boolean
  redactionMode?: 'redacted' | 'original'
}
