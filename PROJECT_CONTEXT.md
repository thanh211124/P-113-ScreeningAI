# PROJECT_CONTEXT.md — P-113 ScreeningAI (BO-01)

> Tài liệu ngữ cảnh nhanh giúp thành viên nhóm và coding agent nắm bắt tức thì kiến trúc, bất biến kỹ thuật và cấu trúc hiện tại của dự án.

## 0. Tổng quan & Tech Stack hiện hành

- **Project**: BO-01 — **P-113 ScreeningAI** (AI Agent hỗ trợ Tuyển dụng & Sàng lọc CV Toàn trình cho Back Office doanh nghiệp).
- **Backend**: Python 3.12 · FastAPI (`/api` và `/api/v1`) · Pydantic v2 · SQLAlchemy 2.0 Async (`asyncpg`) · Alembic (8 revisions).
- **AI / RAG / OCR**:
  - OpenAI-compatible LLM (`gpt-4o-mini` cho JD extraction & CV screening, `gpt-4o` cho sinh kế hoạch phỏng vấn & OpenAI Vision OCR fallback).
  - LangGraph (`src/agents/screening_graph.py` 6-node, `src/agents/interview_graph.py`, `src/agents/graph.py` ReAct) + LangChain Structured Output.
  - RAG `pgvector` (`1536d`, `text-embedding-3-small`) trên bảng `standard_jd_templates`.
  - Hybrid OCR (`Tesseract vie+eng` + `OpenAI Vision` fallback) + `PyMuPDF` PII redaction.
- **Database & Object Storage**: PostgreSQL (Neon / `pgvector:pg16`) + Cloudflare R2 / MinIO S3-compatible.
- **Background Workers**: `screening_worker` & `interview_worker` (dùng hàng đợi PostgreSQL `FOR UPDATE SKIP LOCKED`, cô lập `worker_queue_scope` theo môi trường, chạy nhúng trong FastAPI lifespan hoặc process độc lập).
- **Frontend**: React 19 · Vite 8 · TypeScript · TanStack Query · React Router · react-hook-form + Zod · shadcn/ui · Tailwind CSS 4 (`P-113-frontend/`).
- **Testing & CI**: `ruff`, `pytest` (410 test cases trên 34 files, chạy tích hợp với `pgvector/pgvector:pg16`), `tsc --noEmit`, `vite build` (`.github/workflows/ci.yml`).

## 1. Bốn nguyên tắc bất biến (Invariants)

1. **Code Wins:** Source of truth kỹ thuật nằm ở mã nguồn `src/` và `P-113-frontend/src/`. Khi tài liệu lệch với code, cập nhật tài liệu theo code.
2. **No LLM Arithmetic:** Toàn bộ phép tính số học (năm kinh nghiệm, điểm thành phần/tổng 4 chiều, độ tin cậy, lương Gross↔Net/thuế TNCN/BHXH bằng `Decimal` VN 2026) đều do code Python tính, tuyệt đối không để LLM tự cộng trừ.
3. **Zero PII to LLM:** PII ứng viên (họ tên, email, SĐT, link, ảnh đại diện) được tách và che đen vĩnh viễn trên PDF trước khi gọi AI; bản rõ lưu mã hóa **AES-256-GCM** trong `candidate_pii_vault` và chỉ mở sau `FINAL_SHORTLISTED` kèm audit `PII_UNMASK`.
4. **Untrusted Data & HITL:** CV/JD/Batch Context được xem là dữ liệu không tin cậy, bọc thẻ cách ly `<cv>`/`<jd>` và quét qua `src/agents/guardrails.py`. AI chỉ đề xuất & giải thích (XAI); con người (Recruiter Maker → HR Manager Checker) quyết định cuối.

## 2. Tài liệu chuyên sâu liên quan

- Kiến trúc & Sơ đồ Mermaid: [ARCHITECTURE.md](ARCHITECTURE.md) · [docs/architecture_diagram.md](docs/architecture_diagram.md)
- Đặc tả nghiệp vụ & Thiết kế hệ thống: [docs/SPEC_AND_DESIGN.md](docs/SPEC_AND_DESIGN.md)
- Kiểm thử & Production Readiness: [docs/TESTING.md](docs/TESTING.md) · [eval/PRODUCTION_READINESS.md](eval/PRODUCTION_READINESS.md)
- Nhật ký nhóm & Quyết định kiến trúc: [JOURNAL.md](JOURNAL.md) · [WORKLOG.md](WORKLOG.md)
