-- =============================================================================
-- Migration V2: Seed Initial Data (Roles, Standard Skills, Sample JD)
-- =============================================================================

-- 1. Initial Test Accounts (HR Manager & Senior Recruiter)
-- Passwords:
-- hr_manager@enterprise.com -> Admin@2026 (sha256 hash below)
-- recruiter@enterprise.com  -> Recruiter@2026 (sha256 hash below)
INSERT INTO users (id, email, hashed_password, full_name, role, department)
VALUES
    ('a0000000-0000-0000-0000-000000000001', 'hr_manager@enterprise.com', 'a1949176378417ec6e3e5c9a1d95079a0b22ae8080bc7102efb2518e932454a7', 'Nguyen Van Quan (HR Manager)', 'hr_manager', 'People & Operations'),
    ('a0000000-0000-0000-0000-000000000002', 'recruiter@enterprise.com', 'f7c3bc1d808e04732adf679965ccc34ca7ae3441b17163c4618e77c77aa76077', 'Tran Thi Mai (Senior Recruiter)', 'recruiter', 'Talent Acquisition')
ON CONFLICT (email) DO NOTHING;

-- 2. Standard Skills Taxonomy (ESCO & O*NET reference)
INSERT INTO standard_skills (id, name, code, taxonomy, category, description, aliases)
VALUES
    ('b0000000-0000-0000-0000-000000000001', 'Python', 'ESCO-2512.1', 'ESCO', 'Programming Languages', 'Object-oriented, high-level programming language', '["Python3", "CPython", "Py"]'::jsonb),
    ('b0000000-0000-0000-0000-000000000002', 'FastAPI', 'CUSTOM-TECH-01', 'CUSTOM', 'Web Frameworks', 'Modern, fast web framework for building APIs with Python', '["FastAPI framework", "Fast API"]'::jsonb),
    ('b0000000-0000-0000-0000-000000000003', 'LangGraph', 'CUSTOM-AI-01', 'CUSTOM', 'AI & Agent Frameworks', 'Library for building stateful, multi-actor applications with LLMs', '["LangGraph Agent", "LangChain LangGraph"]'::jsonb),
    ('b0000000-0000-0000-0000-000000000004', 'PostgreSQL', 'ONET-15-1252.00', 'ONET', 'Databases', 'Relational database management system', '["Postgres", "PGSQL", "Neon DB"]'::jsonb),
    ('b0000000-0000-0000-0000-000000000005', 'Docker', 'ESCO-2512.3', 'ESCO', 'DevOps & Cloud', 'Containerization platform', '["Docker container", "Dockerfile"]'::jsonb),
    ('b0000000-0000-0000-0000-000000000006', 'Financial Reconciliation', 'ESCO-2411.2', 'ESCO', 'Back Office Operations', '3-way matching and discrepancy verification of accounting records', '["3-way matching", "Đối soát chứng từ", "Account reconciliation"]'::jsonb),
    ('b0000000-0000-0000-0000-000000000007', 'Personal Income Tax Calculation', 'ESCO-2411.4', 'ESCO', 'Compensation & Benefits', 'Deterministic calculation of income tax and statutory deductions', '["Tính thuế TNCN", "PIT calculation", "Payroll taxation"]'::jsonb)
ON CONFLICT (name) DO NOTHING;

-- 3. Sample Job Description (BO-01)
INSERT INTO job_descriptions (
    id, code, title, department, level, employment_type, location,
    min_salary, max_salary, currency, experience_years_min, experience_years_max,
    education_level, status, raw_text, parsed_criteria, weights, created_by_id
)
VALUES (
    'c0000000-0000-0000-0000-000000000001',
    'JD-BO-01',
    'Senior AI & Back Office Operations Engineer',
    'Operations & Technology',
    'senior',
    'full_time',
    'Hà Nội (Hybrid)',
    30000000.0,
    45000000.0,
    'VND',
    3.0,
    6.0,
    'Đại học / Cử nhân Công nghệ Thông tin hoặc Kinh tế',
    'published',
    'Vị trí: Senior AI & Back Office Operations Engineer\nPhòng ban: Vận hành & Công nghệ\nMức lương: 30.000.000 - 45.000.000 VND\nKinh nghiệm tối thiểu: 3 năm\nMô tả công việc:\n- Thiết kế và triển khai AI Agent tự động hóa bóc tách chứng từ và sàng lọc hồ sơ ứng viên.\n- Phối hợp với bộ phận Back Office để kiểm tra đối soát 3 chiều (hợp đồng, hóa đơn, biên bản giao nhận).\n- Áp dụng các quy tắc kiểm tra số học xác định (100% bằng code), không cho phép sai sót.\nYêu cầu:\n- Thành thạo Python, FastAPI, PostgreSQL, LangGraph.\n- Có kinh nghiệm với hệ thống OCR, PII masking và xử lý tài liệu PDF.\n- Tư duy logic chặt chẽ, am hiểu quy trình đối soát tài chính.',
    '{"domain": "Back Office Automation", "anti_bias_enabled": true, "mandatory_skills": ["Python", "FastAPI", "PostgreSQL", "LangGraph"], "preferred_skills": ["Docker", "Financial Reconciliation"], "min_years_experience": 3.0}'::jsonb,
    '{"skill_weight": 0.4, "domain_weight": 0.15, "education_weight": 0.15, "experience_weight": 0.3}'::jsonb,
    'a0000000-0000-0000-0000-000000000001'
)
ON CONFLICT (code) DO NOTHING;
