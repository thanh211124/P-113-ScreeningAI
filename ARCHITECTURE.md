# Architecture — P-113 ScreeningAI (BO-01)

Tài liệu sơ đồ kiến trúc đầy đủ (thành phần hệ thống, luồng nghiệp vụ 6 giai đoạn, đồ thị LangGraph 6 nút và ranh giới bảo mật PII) được duy trì tại:

- **[Sơ đồ Kiến trúc Hệ thống (Mermaid Diagrams)](docs/architecture_diagram.md)**
- **[Tài liệu Đặc tả & Thiết kế Chi tiết](docs/SPEC_AND_DESIGN.md)**
- **[Tài liệu Kiểm thử & Đánh giá Chất lượng](docs/TESTING.md)**
- **[Đánh giá Mức độ Sẵn sàng Production](eval/PRODUCTION_READINESS.md)**

## Tóm tắt kiến trúc hiện hành

P-113 ScreeningAI (BO-01) tuân theo 4 nguyên tắc bất biến cốt lõi:

1. **No LLM Arithmetic:** Điểm tổng 4 chiều, số năm kinh nghiệm, chỉ số chứng chỉ và tính lương Gross↔Net / thuế TNCN / bảo hiểm xã hội (`Decimal` VN 2026) đều do code Python xác định tính, không để LLM làm số học.
2. **Zero PII to LLM:** File CV trước khi gửi cho AI đều được tách PII và che đen vĩnh viễn trên bản PDF bằng `PyMuPDF`; dữ liệu định danh được mã hóa **AES-256-GCM** trong `candidate_pii_vault` và chỉ mở khóa khi `FINAL_SHORTLISTED` kèm bản ghi `PII_UNMASK` vào `audit_logs`.
3. **Untrusted Data & Anti-Prompt Injection:** CV và JD được bọc trong thẻ dữ liệu cách ly (`<cv>…</cv>`, `<jd>…</jd>`), quét mẫu chèn chỉ dẫn EN/VI ở hai lớp (`guardrails.py`) và kiểm duyệt chống ReDoS trên `Batch Context`.
4. **Human-in-the-Loop (HITL) Maker–Checker:** AI chỉ đề xuất và giải thích (XAI kèm trích dẫn nguyên văn từ CV); **Recruiter (Maker)** đề xuất và **HR Manager (Checker)** chốt quyết định cuối (`Final Gate`) với Optimistic Locking chống ghi đè.

## Kiến trúc 3 tầng chính

| Tầng | Công nghệ & Thành phần thực tế |
|---|---|
| **Frontend SPA** | React 19, Vite 8, TypeScript, TanStack Query, react-hook-form + Zod, shadcn/ui, Tailwind CSS 4 (`P-113-frontend/src/`) |
| **API & AI Orchestration** | Python 3.12, FastAPI (`/api`, `/api/v1`), LangGraph 6-Node (`src/agents/screening_graph.py`), Interview Planner Graph (`src/agents/interview_graph.py`), LangChain Structured Output, Hybrid OCR (`Tesseract` + `OpenAI Vision`), `PyMuPDF`, `reportlab` + `.ics` |
| **Durable Workers & Storage** | 2 worker nền dùng hàng đợi PostgreSQL `FOR UPDATE SKIP LOCKED` (`screening_worker`, `interview_worker`), PostgreSQL (Neon) + `pgvector` (1536d), Object Storage Cloudflare R2 / MinIO |
