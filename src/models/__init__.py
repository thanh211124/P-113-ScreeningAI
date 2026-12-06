from src.models.ai_usage import AIUsageLog
from src.models.base import Base, TimestampMixin, utc_now
from src.models.campaign import JDSourceType, ScoringMode
from src.models.candidate import Candidate, Resume, ResumeAttachment, ResumeDuplicateLog, ResumeStatus
from src.models.extraction_job import CVExtractionBatch, CVExtractionItem
from src.models.hitl import AuditLog, HITLAction, HITLReview
from src.models.interview import InterviewPlan, InterviewQuestion, ManagerPreference
from src.models.interview_email import EmailDraft, EmailSendLog, EmailTemplate, InterviewSlot
from src.models.interview_workflow import (
    CandidatePIIVault,
    InterviewCompensationSnapshot,
    InterviewGenerationJob,
    InterviewPlanRevision,
    InterviewPlanState,
    ResumePrivatePayload,
)
from src.models.job import (
    EmploymentType,
    JDSkill,
    JobDescription,
    JobLevel,
    JobStatus,
    SkillTaxonomy,
    StandardSkill,
)
from src.models.reconciliation import CompensationReconciliation, DocumentReconciliation
from src.models.screening import AIVerdict, Screening, ScreeningStage
from src.models.standard_jd import StandardJDTemplate
from src.models.user import RefreshToken, User, UserRole

__all__ = [
    "Base",
    "TimestampMixin",
    "utc_now",
    # User
    "User",
    "UserRole",
    "RefreshToken",
    # Job & Skills
    "JobDescription",
    "JobStatus",
    "JobLevel",
    "EmploymentType",
    "StandardSkill",
    "SkillTaxonomy",
    "JDSkill",
    # Recruitment Campaign (UC-02) — dùng bảng job_descriptions
    "ScoringMode",
    "JDSourceType",
    # Candidate & Resume
    "Candidate",
    "Resume",
    "ResumeAttachment",
    "ResumeStatus",
    "ResumeDuplicateLog",
    "CVExtractionBatch",
    "CVExtractionItem",
    # Screening
    "Screening",
    "ScreeningStage",
    "AIVerdict",
    # Standard JD RAG Library
    "StandardJDTemplate",
    # AI Usage & Cost Logs
    "AIUsageLog",
    # HITL & Audit
    "HITLReview",
    "HITLAction",
    "AuditLog",
    # Reconciliation
    "CompensationReconciliation",
    "DocumentReconciliation",
    # Interview & Manager Memory
    "ManagerPreference",
    "InterviewPlan",
    "InterviewQuestion",
    "InterviewSlot",
    "EmailTemplate",
    "EmailDraft",
    "EmailSendLog",
    "CandidatePIIVault",
    "ResumePrivatePayload",
    "InterviewPlanState",
    "InterviewPlanRevision",
    "InterviewGenerationJob",
    "InterviewCompensationSnapshot",
]
