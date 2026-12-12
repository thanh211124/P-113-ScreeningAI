# Architecture Diagram — P-113 ScreeningAI (BO-01)

> **Trạng thái tài liệu:** Đồng bộ hoàn toàn với mã nguồn hiện tại trong `src/`, `P-113-frontend/`, `alembic/versions/` và `.github/workflows/ci.yml`.
> Tài liệu chi tiết cấu trúc dữ liệu, RBAC và API xem thêm tại [SPEC_AND_DESIGN.md](SPEC_AND_DESIGN.md).

---

## 1. Sơ đồ Kiến trúc Tổng thể (System Component Architecture)

```mermaid
flowchart TB
    subgraph Client["Frontend SPA (Vercel / Browser)"]
        UI["React 19 + Vite 8 + TypeScript<br/>TanStack Query · shadcn/ui · Tailwind 4"]
        Workspace["4 Luồng Nghiệp vụ Chính<br/>Dashboard · Campaigns · Screening/HITL · Interviews"]
        AdminUI["Admin Console Tách Biệt<br/>Users RBAC · RAG pgvector · AI Costs"]
        UI --> Workspace
        UI --> AdminUI
    end

    subgraph API["Backend API Gateway (AWS EC2 / Docker · FastAPI)"]
        GW["FastAPI App (/api & /api/v1)<br/>GZip · CORS · X-Request-ID · JWT + Refresh Cookie"]
        Routers["Routers:<br/>auth · campaigns · screenings · interviews<br/>interview_emails · admin · v1/chat"]
        Guard["Security & Guardrails Layer<br/>RBAC (Recruiter/HR/Admin) · Anti-Injection<br/>PyMuPDF Redactor · PII Vault (AES-256-GCM)"]
        GW --> Routers --> Guard
    end

    subgraph Workers["Durable Background Workers (Lifespan / Standalone)"]
        SW["screening_worker<br/>FOR UPDATE SKIP LOCKED<br/>Hybrid OCR · PyMuPDF · LangGraph Screening"]
        IW["interview_worker<br/>Outbox Lease & Retry<br/>Kế hoạch 45p + 5–8 câu hỏi · Grounding"]
    end

    subgraph Data["Lưu trữ & Hạ tầng AI"]
        PG[("PostgreSQL (Neon)<br/>+ pgvector (1536d)<br/>Users · Campaigns · Screenings<br/>PII Vault · Audit Logs · AI Usage")]
        R2[("Object Storage<br/>Cloudflare R2 / MinIO<br/>CV gốc & PDF đã che PII")]
        OAI["OpenAI API<br/>gpt-4o-mini (JD & Screening)<br/>gpt-4o (Interview & Vision OCR)<br/>text-embedding-3-small · Billing API"]
        SMTP["SMTP / .ics Builder<br/>Thư mời phỏng vấn cá nhân hóa"]
    end

    UI <-->|HTTPS JSON / Multipart / PDF| GW
    Guard <--> PG
    Guard <--> R2
    Guard <--> OAI
    Guard --> SMTP
    SW <--> PG
    SW <--> R2
    SW <--> OAI
    IW <--> PG
    IW <--> OAI
```

---

## 2. Luồng Nghiệp vụ Đầu-Cuối (6 Giai đoạn)

```mermaid
flowchart LR
    S1["1. UC-02 Tạo Đợt & JD AI<br/>Experienced / OJT Mode<br/>pgvector Standard JD RAG"] --> S2
    S2["2. Batch Upload & Hybrid OCR<br/>PDF/DOCX/Ảnh/ZIP (tối đa 100)<br/>Batch Context (Soft/Strict)<br/>PyMuPDF che PII → R2"] --> S3
    S3["3. LangGraph Sàng lọc<br/>Hard Gates (Python)<br/>+ Semantic 4 Chiều<br/>+ Tự sửa trích dẫn"] --> S4
    S4["4. Blind Shortlist & HITL<br/>Mã ẩn danh CAND-xxxx<br/>PDF che PII song song XAI<br/>Maker đề xuất → Checker chốt"] --> S5
    S5["5. Vòng 2 & PII Vault<br/>interview_worker sinh câu hỏi<br/>Mở PII (AES-GCM + Audit)<br/>Gross↔Net Decimal · Email .ics"]
    Admin["6. Admin Console<br/>Cấp User nội bộ<br/>Quản trị RAG pgvector<br/>Theo dõi chi phí OpenAI"] -. Quản trị & Giám sát .-> S1
    Admin -. Đồng bộ Token & Billing .-> S3
```

---

## 3. Đồ thị Sàng lọc LangGraph 6 Nút (`src/agents/screening_graph.py`)

```mermaid
flowchart TD
    IN(["CV ẩn danh + JD đã khóa + Batch Context"]) --> N1

    N1["1. hard_knockout_gate<br/>(Python Deterministic)<br/>Kiểm tra năm KN · Trần lương · Thiếu sạch mandatory skills"]
    N1 -->|FAIL| N2["2. short_circuit_reject<br/>(0 token LLM)<br/>Ghi lý do loại cứng"]
    N2 --> OUT(["END → screenings"])

    N1 -->|PASS| N3["3. retrieve_jd_benchmark<br/>(pgvector Standard JD RAG)<br/>Truy xuất top-k rubric & seniority"]
    N3 --> N4["4. semantic_score<br/>(gpt-4o-mini Structured Output)<br/>Chấm 4 trụ cột + trích dẫn CV + quét Injection"]
    N4 --> N5["5. verify_evidence<br/>(Python Grounding Check)<br/>Đối chiếu từng trích dẫn nguyên văn với CV"]

    N5 -->|Còn trích dẫn chưa khớp & repair < max| N6["6. self_repair_evidence<br/>(Tối đa 1 lượt tự sửa)"]
    N6 --> N5

    N5 -->|Đã xác minh hoặc hết lượt| N7["compute_weighted_verdict<br/>(100% Python Arithmetic — No LLM Arithmetic)<br/>Tính overall_score · verdict · confidence_score"]
    N7 --> OUT
```

---

## 4. Ranh giới Bảo mật & Zero PII to LLM (`cv_parser`, `pdf_redactor`, `pii_vault`)

```mermaid
sequenceDiagram
    autonumber
    participant R as Recruiter (Maker)
    participant API as FastAPI + PyMuPDF Redactor
    participant R2 as R2 / MinIO Storage
    participant Vault as candidate_pii_vault (AES-256-GCM)
    participant AI as Screening / Interview LLM
    participant HR as HR Manager (Checker)

    R->>API: Upload Batch CV (PDF/DOCX/Ảnh/ZIP)
    API->>R2: Lưu file gốc (chỉ trả URL khi đã Final Gate hoặc theo quyền)
    API->>API: Hybrid OCR (Tesseract → Vision fallback) & Tách PII
    API->>Vault: Mã hóa Họ tên, Email, SĐT, Link bằng AES-256-GCM
    API->>R2: Lưu bản PDF đã che đen vĩnh viễn PII & ảnh đại diện
    API->>AI: Chỉ gửi anonymized_text (ZERO PII) + mã CAND-xxxx
    AI-->>API: Điểm 4 chiều + Trích dẫn nguyên văn
    R->>API: Đề xuất Shortlist (Blind Mode)
    HR->>API: Chốt FINAL_SHORTLISTED (Final Gate)
    HR->>API: Yêu cầu mở thông tin liên hệ (chọn lý do)
    API->>Vault: Giải mã PII & ghi PII_UNMASK vào audit_logs
    API-->>HR: Trả thông tin liên hệ + kích hoạt gửi Email .ics
```

---

## 5. Mô tả Thành phần Mã nguồn Hiện hành

| Nhóm | Đường dẫn chính | Trách nhiệm |
|---|---|---|
| **API Routes** | `src/api/auth.py`, `campaigns.py`, `screenings.py`, `interviews.py`, `interview_emails.py`, `admin.py`, `routes.py` | Mount song song `/api` và `/api/v1`, chuẩn hóa lỗi `{code, message, request_id}` |
| **AI Graphs & Guardrails** | `src/agents/screening_graph.py`, `interview_graph.py`, `guardrails.py` | Sàng lọc 6-node, sinh kế hoạch phỏng vấn có kiểm chứng trích dẫn, chặn Prompt Injection & ReDoS |
| **Core Services** | `src/services/jd_ai_parser.py`, `jd_rag_service.py`, `ocr_service.py`, `pdf_redactor.py`, `pii_vault.py`, `hitl_service.py`, `compensation_calculator.py`, `ics_builder.py`, `ai_usage_service.py`, `openai_billing_service.py` | Xử lý JD RAG, Hybrid OCR, che đen PDF, mã hóa AES-GCM, tính lương Decimal VN 2026, xuất `.ics` / PDF, đồng bộ chi phí |
| **Workers** | `src/workers/screening_worker.py`, `src/workers/interview_worker.py` | Chạy nhúng trong FastAPI lifespan hoặc độc lập, cô lập hàng đợi theo `worker_queue_scope` (`prod`/`dev`) |
| **Database & Storage** | `src/models/*.py`, `alembic/versions/*.py`, `src/services/storage_service.py` | PostgreSQL Neon + `pgvector` (8 Alembic migrations), Cloudflare R2 / MinIO cho file gốc & PDF ẩn danh |
| **Frontend** | `P-113-frontend/src/pages/**`, `features/**`, `api/**` | 15 trang chia 2 không gian Recruiter/HR và Admin Console, lazy-load route, hỗ trợ Dark Mode & Blind Mode |
