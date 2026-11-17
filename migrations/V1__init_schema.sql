-- =============================================================================
-- Migration V1: Initial Schema for Back Office AI Screening Agent (BO-01)
-- Database: PostgreSQL (Neon Serverless)
-- =============================================================================

-- Enable UUID extension if needed
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- -----------------------------------------------------------------------------
-- 1. ENUM TYPES
-- -----------------------------------------------------------------------------
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'user_role_enum') THEN
        CREATE TYPE user_role_enum AS ENUM ('recruiter', 'hr_manager', 'admin');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'job_status_enum') THEN
        CREATE TYPE job_status_enum AS ENUM ('draft', 'published', 'closed', 'archived');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'job_level_enum') THEN
        CREATE TYPE job_level_enum AS ENUM ('intern', 'junior', 'mid', 'senior', 'lead', 'manager');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'employment_type_enum') THEN
        CREATE TYPE employment_type_enum AS ENUM ('full_time', 'part_time', 'contract', 'remote');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'skill_taxonomy_enum') THEN
        CREATE TYPE skill_taxonomy_enum AS ENUM ('ESCO', 'ONET', 'CUSTOM');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'resume_status_enum') THEN
        CREATE TYPE resume_status_enum AS ENUM ('pending', 'parsing', 'parsed', 'failed');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'screening_stage_enum') THEN
        CREATE TYPE screening_stage_enum AS ENUM ('new', 'screened', 'shortlisted', 'rejected', 'interview_scheduled', 'hired');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ai_verdict_enum') THEN
        CREATE TYPE ai_verdict_enum AS ENUM ('strong_match', 'potential_match', 'not_fit', 'uncertain');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'hitl_action_enum') THEN
        CREATE TYPE hitl_action_enum AS ENUM ('approve_shortlist', 'reject', 'override_score', 'request_reassessment');
    END IF;
END $$;

-- -----------------------------------------------------------------------------
-- 2. CORE TABLES
-- -----------------------------------------------------------------------------

-- Users & Authentication (Multi-Role: Recruiter, HR Manager, Admin)
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) UNIQUE NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    role user_role_enum NOT NULL DEFAULT 'recruiter',
    department VARCHAR(100),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_verified BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);

-- Refresh Tokens (Revocation & Session Security)
CREATE TABLE IF NOT EXISTS refresh_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(255) UNIQUE NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    is_revoked BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user_id ON refresh_tokens(user_id);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_hash ON refresh_tokens(token_hash);

-- Standard Skills Taxonomy (ESCO / O*NET / Custom)
CREATE TABLE IF NOT EXISTS standard_skills (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(150) UNIQUE NOT NULL,
    code VARCHAR(50),
    taxonomy skill_taxonomy_enum NOT NULL DEFAULT 'CUSTOM',
    category VARCHAR(100) NOT NULL DEFAULT 'Technical',
    description TEXT,
    aliases JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_standard_skills_name ON standard_skills(name);
CREATE INDEX IF NOT EXISTS idx_standard_skills_code ON standard_skills(code);
CREATE INDEX IF NOT EXISTS idx_standard_skills_taxonomy ON standard_skills(taxonomy);

-- Job Descriptions
CREATE TABLE IF NOT EXISTS job_descriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code VARCHAR(50) UNIQUE NOT NULL,
    title VARCHAR(255) NOT NULL,
    department VARCHAR(100) NOT NULL,
    level job_level_enum NOT NULL DEFAULT 'mid',
    employment_type employment_type_enum NOT NULL DEFAULT 'full_time',
    location VARCHAR(100),
    min_salary NUMERIC(15, 2),
    max_salary NUMERIC(15, 2),
    currency VARCHAR(10) NOT NULL DEFAULT 'VND',
    experience_years_min FLOAT NOT NULL DEFAULT 0.0,
    experience_years_max FLOAT,
    education_level VARCHAR(100),
    status job_status_enum NOT NULL DEFAULT 'published',
    raw_text TEXT NOT NULL,
    parsed_criteria JSONB NOT NULL DEFAULT '{}'::jsonb,
    weights JSONB NOT NULL DEFAULT '{"skill_weight": 0.40, "experience_weight": 0.30, "education_weight": 0.15, "domain_weight": 0.15}'::jsonb,
    created_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_job_descriptions_code ON job_descriptions(code);
CREATE INDEX IF NOT EXISTS idx_job_descriptions_title ON job_descriptions(title);
CREATE INDEX IF NOT EXISTS idx_job_descriptions_status ON job_descriptions(status);

-- JD Skills Mapping
CREATE TABLE IF NOT EXISTS jd_skills (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES job_descriptions(id) ON DELETE CASCADE,
    skill_id UUID NOT NULL REFERENCES standard_skills(id) ON DELETE CASCADE,
    is_mandatory BOOLEAN NOT NULL DEFAULT TRUE,
    min_years FLOAT NOT NULL DEFAULT 0.0,
    weight FLOAT NOT NULL DEFAULT 1.0
);
CREATE INDEX IF NOT EXISTS idx_jd_skills_job_id ON jd_skills(job_id);
CREATE INDEX IF NOT EXISTS idx_jd_skills_skill_id ON jd_skills(skill_id);

-- Candidates (Masked Candidate Code for Anti-Bias Review)
CREATE TABLE IF NOT EXISTS candidates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    masked_code VARCHAR(50) UNIQUE NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL,
    phone VARCHAR(50),
    date_of_birth DATE,
    gender VARCHAR(20),
    address VARCHAR(255),
    current_title VARCHAR(150),
    total_experience_years FLOAT NOT NULL DEFAULT 0.0,
    highest_education VARCHAR(100),
    linkedin_url VARCHAR(255),
    github_url VARCHAR(255),
    is_blacklisted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_candidates_masked_code ON candidates(masked_code);
CREATE INDEX IF NOT EXISTS idx_candidates_email ON candidates(email);

-- Resumes (SHA-256 for deduplication, Anonymized Text, Token Tracker)
CREATE TABLE IF NOT EXISTS resumes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    candidate_id UUID NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    original_filename VARCHAR(255) NOT NULL,
    storage_path VARCHAR(500) NOT NULL,
    file_hash VARCHAR(64) NOT NULL,
    file_size_bytes INT NOT NULL,
    mime_type VARCHAR(100) NOT NULL DEFAULT 'application/pdf',
    ocr_raw_text TEXT NOT NULL DEFAULT '',
    anonymized_text TEXT NOT NULL DEFAULT '',
    parsed_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    status resume_status_enum NOT NULL DEFAULT 'pending',
    parse_error TEXT,
    token_usage JSONB NOT NULL DEFAULT '{"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0}'::jsonb,
    uploaded_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_resumes_candidate_id ON resumes(candidate_id);
CREATE INDEX IF NOT EXISTS idx_resumes_file_hash ON resumes(file_hash);
CREATE INDEX IF NOT EXISTS idx_resumes_status ON resumes(status);

-- Resume Duplicate Detection Log (Fraud & Re-application check)
CREATE TABLE IF NOT EXISTS resume_duplicates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_resume_id UUID NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
    matched_resume_id UUID NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
    similarity_score FLOAT NOT NULL,
    detection_type VARCHAR(50) NOT NULL DEFAULT 'exact_hash',
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Screenings (Multi-dimensional scoring, Deterministic Code vs Semantic LLM, HITL)
CREATE TABLE IF NOT EXISTS screenings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES job_descriptions(id) ON DELETE CASCADE,
    candidate_id UUID NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    resume_id UUID NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
    stage screening_stage_enum NOT NULL DEFAULT 'new',
    rank_position INT,
    overall_score FLOAT NOT NULL DEFAULT 0.0,
    skill_score FLOAT NOT NULL DEFAULT 0.0,
    experience_score FLOAT NOT NULL DEFAULT 0.0,
    education_score FLOAT NOT NULL DEFAULT 0.0,
    deterministic_score FLOAT NOT NULL DEFAULT 0.0,
    semantic_score FLOAT NOT NULL DEFAULT 0.0,
    score_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_verdict ai_verdict_enum NOT NULL DEFAULT 'uncertain',
    ai_rationale TEXT NOT NULL DEFAULT '',
    confidence_score FLOAT NOT NULL DEFAULT 0.0,
    flags JSONB NOT NULL DEFAULT '{"date_overlap_detected": false, "salary_expectation_exceeded": false, "missing_mandatory_skills": [], "anomalies": []}'::jsonb,
    is_shortlisted BOOLEAN NOT NULL DEFAULT FALSE,
    is_rejected BOOLEAN NOT NULL DEFAULT FALSE,
    reviewed_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TIMESTAMPTZ,
    reviewer_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_screenings_job_id ON screenings(job_id);
CREATE INDEX IF NOT EXISTS idx_screenings_candidate_id ON screenings(candidate_id);
CREATE INDEX IF NOT EXISTS idx_screenings_stage ON screenings(stage);
CREATE INDEX IF NOT EXISTS idx_screenings_overall_score ON screenings(overall_score);
CREATE INDEX IF NOT EXISTS idx_screenings_shortlist ON screenings(is_shortlisted);

-- HITL Review Log (Human-In-The-Loop Audit)
CREATE TABLE IF NOT EXISTS hitl_reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    screening_id UUID NOT NULL REFERENCES screenings(id) ON DELETE CASCADE,
    reviewer_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reviewer_role VARCHAR(50) NOT NULL,
    action hitl_action_enum NOT NULL,
    previous_stage VARCHAR(50) NOT NULL,
    new_stage VARCHAR(50) NOT NULL,
    original_score FLOAT NOT NULL,
    adjusted_score FLOAT,
    feedback_reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_hitl_reviews_screening_id ON hitl_reviews(screening_id);

-- Immutable Audit Log
CREATE TABLE IF NOT EXISTS audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    action VARCHAR(100) NOT NULL,
    entity_table VARCHAR(100) NOT NULL,
    entity_id UUID,
    old_values JSONB,
    new_values JSONB,
    ip_address VARCHAR(45),
    user_agent VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs(action);
CREATE INDEX IF NOT EXISTS idx_audit_logs_table ON audit_logs(entity_table);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at ON audit_logs(created_at);

-- Compensation Reconciliation (100% Deterministic Code Calculations, Zero LLM Math)
CREATE TABLE IF NOT EXISTS compensation_reconciliations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    screening_id UUID NOT NULL REFERENCES screenings(id) ON DELETE CASCADE,
    expected_salary NUMERIC(15, 2) NOT NULL,
    jd_budget_min NUMERIC(15, 2) NOT NULL,
    jd_budget_max NUMERIC(15, 2) NOT NULL,
    currency VARCHAR(10) NOT NULL DEFAULT 'VND',
    calculated_gross NUMERIC(15, 2) NOT NULL,
    estimated_pit NUMERIC(15, 2) NOT NULL DEFAULT 0.0,
    social_insurance NUMERIC(15, 2) NOT NULL DEFAULT 0.0,
    employer_total_cost NUMERIC(15, 2) NOT NULL DEFAULT 0.0,
    variance_from_budget_max NUMERIC(15, 2) NOT NULL DEFAULT 0.0,
    is_within_budget BOOLEAN NOT NULL DEFAULT TRUE,
    reconciliation_status VARCHAR(50) NOT NULL DEFAULT 'compliant',
    calculation_trace JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_compensation_screening_id ON compensation_reconciliations(screening_id);

-- Document Reconciliation (3-Way Matching for Back Office Records)
CREATE TABLE IF NOT EXISTS document_reconciliations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    screening_id UUID REFERENCES screenings(id) ON DELETE CASCADE,
    entity_type VARCHAR(100) NOT NULL DEFAULT 'candidate_verification',
    doc_a_reference VARCHAR(255) NOT NULL,
    doc_b_reference VARCHAR(255) NOT NULL,
    doc_c_reference VARCHAR(255) NOT NULL,
    match_status VARCHAR(50) NOT NULL DEFAULT 'matched',
    rules_evaluated JSONB NOT NULL DEFAULT '{}'::jsonb,
    discrepancies JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_exception_approved BOOLEAN NOT NULL DEFAULT FALSE,
    approved_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Manager Preferences (Memory for HR Managers' Priorities)
CREATE TABLE IF NOT EXISTS manager_preferences (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    manager_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    department VARCHAR(100) NOT NULL,
    preference_key VARCHAR(100) NOT NULL,
    preference_value JSONB NOT NULL DEFAULT '{}'::jsonb,
    weight_adjustments JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_manager_pref_manager_id ON manager_preferences(manager_id);

-- Interview Plans
CREATE TABLE IF NOT EXISTS interview_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    screening_id UUID NOT NULL REFERENCES screenings(id) ON DELETE CASCADE,
    job_id UUID NOT NULL REFERENCES job_descriptions(id) ON DELETE CASCADE,
    candidate_id UUID NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    interviewer_id UUID REFERENCES users(id) ON DELETE SET NULL,
    stage_type VARCHAR(50) NOT NULL DEFAULT 'technical_round',
    scheduled_at TIMESTAMPTZ,
    duration_minutes INT NOT NULL DEFAULT 45,
    status VARCHAR(50) NOT NULL DEFAULT 'planned',
    meeting_link VARCHAR(500),
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_interview_plans_screening_id ON interview_plans(screening_id);

-- Personalized Interview Questions
CREATE TABLE IF NOT EXISTS interview_questions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    interview_plan_id UUID NOT NULL REFERENCES interview_plans(id) ON DELETE CASCADE,
    category VARCHAR(50) NOT NULL DEFAULT 'technical_depth',
    question_text TEXT NOT NULL,
    rationale TEXT NOT NULL,
    target_skill_or_gap VARCHAR(100) NOT NULL,
    context_citation TEXT,
    evaluation_rubric JSONB NOT NULL DEFAULT '{}'::jsonb,
    order_index INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_interview_questions_plan_id ON interview_questions(interview_plan_id);
