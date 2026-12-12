# Tài liệu Đặc tả & Thiết kế Hệ thống — P-113 ScreeningAI (BO-01)

> **Phiên bản:** Đồng bộ mã nguồn hiện tại (`src/`, `alembic/versions/`, `P-113-frontend/src/`).
> Tài liệu sơ đồ trực quan xem tại [architecture_diagram.md](architecture_diagram.md); bằng chứng kiểm thử xem tại [TESTING.md](TESTING.md).

---

## 1. Mục tiêu & Phạm vi Bài toán (BO-01)

**P-113 ScreeningAI** là hệ thống trợ lý AI hỗ trợ quy trình tuyển dụng toàn trình cho khối Back Office doanh nghiệp (Recruiter, HR Manager và System Admin), giải quyết 3 điểm nghẽn chính:

1. **Quá tải sàng lọc CV thủ công:** Đọc và đối chiếu hàng trăm CV đa định dạng (`PDF`, `DOCX`, ảnh scan, `ZIP` kèm chứng chỉ) theo nhiều tiêu chí JD không đồng nhất giữa các người duyệt.
2. **Rủi ro thiên kiến & lộ dữ liệu cá nhân (PII):** Xem tên/giới tính/email trước khi chốt dễ gây thiên vị; gửi thẳng CV chứa PII cho LLM gây rủi ro bảo mật và không có dấu vết truy xuất (`audit_logs`).
3. **Chuẩn bị Phỏng vấn Vòng 2 rời rạc & dễ sai sót số học:** Câu hỏi phỏng vấn chung chung không xoáy vào lỗ hổng ứng viên; tính lương Gross↔Net, thuế TNCN, BHXH thủ công dễ sai số.

### 4 Nguyên tắc Thiết kế Bất biến

| Nguyên tắc | Cách hiện thực trong mã nguồn |
|---|---|
| **1. No LLM Arithmetic** | Số năm kinh nghiệm, điểm chứng chỉ, điểm tổng hợp 4 chiều (`compute_weighted_verdict`) và máy tính lương Gross↔Net VN 2026 (`Decimal` trong `compensation_calculator.py`) 100% do code Python thực hiện. |
| **2. Zero PII to LLM** | `cv_parser.py` & `pdf_redactor.py` tách PII và che đen vĩnh viễn trên PDF (kể cả ảnh đại diện & hyperlink); LLM chỉ nhận `anonymized_text` và mã `CAND-xxxx`. PII gốc mã hóa **AES-256-GCM** trong `candidate_pii_vault`. |
| **3. Anti-Prompt Injection & Untrusted Data** | CV và JD được bọc thẻ cách ly (`<cv>…</cv>`, `<jd>…</jd>`), quét 2 lớp qua `src/agents/guardrails.py` (EN + VI, chống ReDoS trên `batch_context_service.py`) và đối chiếu trích dẫn nguyên văn (`verify_evidence` + 1-pass `self_repair`). |
| **4. Human-in-the-Loop (Maker–Checker)** | AI chỉ gợi ý điểm và trích dẫn XAI. **Recruiter (Maker)** đề xuất; **HR Manager (Checker)** phê duyệt `FINAL_SHORTLISTED`, trả lại hoặc từ chối với Optimistic Locking (`version`). |

---

## 2. Đặc tả Vai trò & Phân quyền (RBAC)

Đăng ký công khai mặc định **bị khóa** (`ALLOW_PUBLIC_REGISTRATION=false`); tài khoản nội bộ do Admin cấp phát qua Admin Console (`/admin/users`) hoặc script seed (`scripts/seed_admin.py`, `scripts/seed_hr_manager.py`).

| Vai trò (`UserRole`) | Quyền hạn chính | Không gian làm việc |
|---|---|---|
| `recruiter` (**Maker**) | Tạo/sửa đợt tuyển dụng, bóc JD, tải batch CV, xem Blind Shortlist & XAI, đề xuất (`propose` / `bulk-propose`) hoặc nháp override, quản lý lịch & xuất phiếu phỏng vấn (không mở PII khi chưa được phép). | `/dashboard`, `/campaigns`, `/screening`, `/interviews`, `/settings` |
| `hr_manager` (**Checker**) | Toàn bộ quyền nghiệp vụ + chốt **Final Gate** (`FINAL_SHORTLISTED` / `FINAL_REJECTED` / trả lại sơ duyệt), duyệt override, thiết lập `ManagerPreference`, mở khóa PII Vault (`pii/reveal`, ghi audit `PII_UNMASK`), gửi email `.ics`. | Không gian tuyển dụng + quyền Checker Final Gate |
| `admin` (**System Admin**) | Quản trị tài khoản nội bộ (tạo/sửa/khóa/đặt lại mật khẩu), quản trị thư viện RAG `pgvector` (`/admin/rag`), theo dõi telemetry & đồng bộ hóa đơn OpenAI (`/admin/ai-costs`). | Cổng **Admin Console** tách biệt (`/admin`, `/admin/users`, `/admin/rag`, `/admin/ai-costs`) |

---

## 3. Đặc tả Chức năng Chi tiết (6 Phân hệ)

### 3.1 UC-02 — Đợt tuyển dụng & Bóc tách JD AI + RAG
- Hỗ trợ nhập JD dạng văn bản hoặc file (`PDF`, `DOCX`, `TXT`), xem thử trước khi lưu (`POST /api/campaigns/jd/preview`).
- `jd_ai_parser.py` dùng `gpt-4o-mini` (LangChain Structured Output) + `jd_rag_service.py` đối chiếu thư viện `standard_jd_templates` (`pgvector`, `1536d`), lọc lại bằng Regex cho số năm kinh nghiệm/GPA/chứng chỉ và tự động lùi về rule-based khi không có API key.
- **2 chế độ chấm điểm (`ScoringMode`):**
  - `experienced`: Kỹ năng `40%` · Kinh nghiệm `30%` · Học vấn `15%` · Domain/Tiềm năng `15%`.
  - `ojt_fresher`: Kỹ năng `40%` · Kinh nghiệm `5%` · Học vấn `30%` · Domain/Tiềm năng `25%` (bỏ loại cứng theo số năm kinh nghiệm).
- Đợt tuyển tự động chuyển `closed` khi quá `end_date`; **khóa sửa JD và chế độ chấm** ngay khi đã có hồ sơ được sàng lọc để bảo đảm công bằng điểm số.

### 3.2 Nạp CV Hàng loạt, Batch Context, Hybrid OCR & Che PII
- `POST /api/campaigns/{id}/resumes/batch` nhận tối đa `100` file/lô (`PDF`, `DOCX`, ảnh `PNG/JPG/WEBP`, hoặc `ZIP`), kiểm tra magic bytes, chống zip-bomb, phát hiện trùng lặp theo nội dung hash và tự động ghép file chứng chỉ đi kèm (`resume_attachments`, `certificate_verifier.py`).
- **Batch Context Filtering:** Cho phép Recruiter nhập ngữ cảnh bổ sung cho lô CV ở 2 chế độ (`soft` ưu tiên / `strict` lọc cứng), kiểm duyệt 2 lớp chống thiên kiến và regex an toàn chống ReDoS (`batch_context_service.py`).
- **Worker nền (`screening_worker.py`):** Nhận job qua `FOR UPDATE SKIP LOCKED` trên `cv_extraction_batches` & `cv_extraction_items` (cô lập hàng đợi theo `worker_queue_scope` giữa `prod` và `dev`).
- **Hybrid OCR (`ocr_service.py`) & Che PII (`pdf_redactor.py`):** File PDF scan hoặc ảnh chạy qua Tesseract (`vie+eng`), tự động chuyển sang OpenAI Vision nếu mật độ ký tự thấp; sau đó `PyMuPDF` tạo bản PDF đã che đen vĩnh viễn PII + ảnh đại diện + hyperlink và lưu cả bản gốc lẫn bản ẩn danh lên Cloudflare R2 / MinIO.

### 3.3 Sàng lọc 2 Giai đoạn, Blind Mode, XAI & HITL Maker–Checker
- Đồ thị LangGraph 6 nút (`src/agents/screening_graph.py`):
  1. `hard_knockout_gate` (Python): kiểm tra kinh nghiệm tối thiểu, trần lương, thiếu toàn bộ kỹ năng bắt buộc. Nếu rớt → `short_circuit_reject` (**0 token LLM**).
  2. `retrieve_jd_benchmark`: truy vấn Top-K mẫu JD chuẩn từ `pgvector`.
  3. `semantic_score`: `gpt-4o-mini` chấm ngữ nghĩa 4 chiều kèm trích dẫn nguyên văn và gắn cờ injection.
  4. `verify_evidence`: đối chiếu từng trích dẫn với `anonymized_text`.
  5. `self_repair_evidence`: tối đa 1 lượt tự sửa nếu phát hiện trích dẫn lệch nguyên văn.
  6. `compute_weighted_verdict`: Python tính điểm tổng, nhãn (`strong_match` / `potential_match` / `not_fit` / `uncertain`) và độ tin cậy.
- **Blind Shortlist & Side-by-Side XAI:** Bắt buộc hiển thị mã `CAND-xxxx`, đặt bản PDF đã che PII song song với bảng điểm 4 chiều, cảnh báo chứng chỉ/injection và nút nhảy tới vị trí trích dẫn.
- **HITL Maker–Checker:** Recruiter đề xuất hàng loạt/từng hồ sơ (`propose`, `auto-shortlist`), HR Manager chốt `final-decision` (ghi bảng `hitl_reviews` + `audit_logs`, bảo vệ bởi Optimistic Locking `version`).

### 3.4 Vòng 2: PII Vault, Kế hoạch Phỏng vấn, Lương & Email `.ics`
- **UC-22 Outbox & `interview_worker.py`:** Khi chốt `FINAL_SHORTLISTED`, hệ thống tạo job trong `interview_generation_jobs`. Worker chạy `gpt-4o` sinh lộ trình `45 phút` cùng `5–8 câu hỏi` bám sát kỹ năng còn thiếu và `manager_preferences`, kiểm chứng mọi trích dẫn CV/JD trước khi kích hoạt bản nháp (`interview_plan_revisions`).
- **UC-09 PII Vault:** Chỉ sau `FINAL_SHORTLISTED`, HR Manager mới được mở PII (`POST .../pii/reveal` kèm `reason`), giải mã từ `candidate_pii_vault` (`AES-256-GCM`) và ghi sự kiện `PII_DE_ANONYMIZED` (`PII_UNMASK`) + `Cache-Control: no-store`.
- **UC-08 Đãi ngộ & Xuất phiếu / Email:**
  - `compensation_calculator.py`: tính **Gross ↔ Net**, BHXH/BHYT/BHTN và thuế TNCN lũy tiến bằng `Decimal` theo biểu thuế Việt Nam `2026` (`Vùng I–IV`), đối chiếu ngân sách JD và lưu `interview_compensation_snapshots`.
  - Xuất phiếu Markdown / PDF tiếng Việt (`reportlab` + font Noto Sans).
  - Quản lý slot phỏng vấn, mẫu email (`email_templates`), bản nháp (`email_drafts`) và gửi thư mời kèm file lịch **iCalendar (`.ics`)** qua `ics_builder.py` & `interview_email_service.py`.

### 3.5 Admin Console (`/admin/*`)
- **Overview (`/api/admin/overview`):** Thống kê người dùng, đợt tuyển, CV, độ phủ vector RAG, chi phí AI 30 ngày so với ngân sách `AI_MONTHLY_BUDGET_USD`.
- **User Management (`/api/admin/users`):** Cấp mới, sửa vai trò/phòng ban, khóa/mở tài khoản, đặt lại mật khẩu.
- **RAG Governance (`/api/admin/rag/*`):** CRUD mẫu JD chuẩn, upload PDF/DOCX tạo template mới, tái lập chỉ mục vector (`reindex`) và kiểm thử độ tương đồng cosine trực tiếp (`search-test`).
- **AI Cost Analytics (`/api/admin/ai-costs/*`):** Phân tích token/USD theo tính năng, model, chiến dịch, log chi tiết và đồng bộ hóa đơn thực tế từ OpenAI Organization Billing API.

---

## 4. Thiết kế Cơ sở dữ liệu (PostgreSQL + pgvector)

### 4.1 Chuỗi Alembic Migrations (`alembic/versions/`)
1. `801315cad5ed_initial_bo01_schema.py` — Khởi tạo bảng người dùng, đợt tuyển, JD, ứng viên, CV, sàng lọc, HITL, audit.
2. `a1b2c3d4e5f6_add_resume_attachments_table.py` — Bảng chứng chỉ & tài liệu đính kèm hồ sơ.
3. `0c463709dc64_add_isolated_interview_workflow_tables_.py` — PII Vault (`candidate_pii_vault`), phiên bản kế hoạch Vòng 2, outbox jobs, compensation snapshots.
4. `b2c3d4e5f6a7_add_cv_extraction_queue_tables.py` — Hàng đợi xử lý lô `cv_extraction_batches` & `cv_extraction_items`.
5. `c3d4e5f6a7b8_add_standard_jd_rag_table.py` — Extension `pgvector` và bảng `standard_jd_templates` (`vector(1536)`).
6. `d4e5f6a7b8c9_add_interview_email_draft_tables.py` — Bảng `interview_slots`, `email_templates`, `email_drafts`, `email_send_logs`.
7. `e5f6a7b8c9d0_add_ai_usage_logs_table.py` — Telemetry sử dụng LLM `ai_usage_logs`.
8. `f6a7b8c9d0e1_add_batch_context_to_extraction_batches.py` — Ngữ cảnh bổ sung `batch_context` cho từng lô upload CV.

### 4.2 Sơ đồ Quan hệ Thực thể Cốt lõi (ER Diagram)

```mermaid
erDiagram
    users ||--o{ job_descriptions : creates
    users ||--o{ hitl_reviews : reviews
    users ||--o{ manager_preferences : configures
    job_descriptions ||--o{ jd_skills : contains
    job_descriptions ||--o{ cv_extraction_batches : receives
    job_descriptions ||--o{ screenings : evaluates
    candidates ||--o{ resumes : owns
    candidates ||--o| candidate_pii_vault : encrypts
    resumes ||--o{ resume_attachments : attaches
    resumes ||--o{ screenings : scored_in
    screenings ||--o{ hitl_reviews : tracks
    screenings ||--o| interview_plan_state : manages
    screenings ||--o{ interview_plan_revisions : versions
    screenings ||--o{ interview_generation_jobs : triggers
    screenings ||--o{ interview_compensation_snapshots : calculates
    screenings ||--o{ email_drafts : invites
```

---

## 5. Thiết kế Giao diện & Đường dẫn Frontend (`P-113-frontend/src/`)

> Tài liệu Wireframe & liên kết Figma tham khảo từ bản thiết kế gốc: [WIREFRAME_UI_FLOW.md](WIREFRAME_UI_FLOW.md).

| Route | Trang (`src/pages/`) | Chức năng |
|---|---|---|
| `/login`, `/register`, `/forgot-password` | `login-page.tsx`, `register-page.tsx` | Đăng nhập nội bộ + Google OAuth (đăng ký công khai bị khóa mặc định) |
| `/dashboard` | `dashboard-page.tsx` | Tổng quan 4 bước, thống kê đợt tuyển theo thời gian thực |
| `/campaigns`, `/campaigns/new`, `/campaigns/:id` | `campaigns-page.tsx`, `campaign-create-page.tsx`, `campaign-detail-page.tsx` | Quản lý đợt, bóc tách JD AI + RAG, tải batch CV & theo dõi tiến độ worker |
| `/screening` | `screening-hub-page.tsx` | Blind Shortlist, Side-by-Side PDF che PII & XAI, HITL Maker–Checker |
| `/interviews` | `interviews-page.tsx` | Chuẩn bị Vòng 2, mở PII Vault, sửa câu hỏi, Gross↔Net, xuất PDF & gửi Email `.ics` |
| `/reconciliation`, `/settings` | `settings-page.tsx` | Cấu hình tiêu chí ưu tiên cá nhân & đối soát |
| `/admin`, `/admin/users`, `/admin/rag`, `/admin/ai-costs` | `pages/admin/*.tsx` | Cổng Admin Console tách biệt (lazy-loaded code splitting) |
