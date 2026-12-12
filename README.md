# P-113 ScreeningAI (BO-01)

> Recruiter mất nhiều giờ đọc CV thủ công và chuẩn bị phỏng vấn rời rạc → **P-113 ScreeningAI** tự động bóc tách JD đối chiếu RAG, đọc CV đa định dạng bằng Hybrid OCR & che đen PII vĩnh viễn, chấm điểm 4 chiều kèm giải thích XAI bằng LangGraph, kiểm duyệt 2 lớp Human-in-the-Loop (Maker–Checker), rồi sinh kế hoạch phỏng vấn Vòng 2, tính lương Gross↔Net và gửi thư mời lịch `.ics` — dành cho **Recruiter, HR Manager và System Admin** khối Back Office doanh nghiệp.

Xây dựng trên AI20K Agent Template (VinUni). Bộ tài liệu hướng dẫn gốc của template: [docs/guide/](docs/guide/).

---

## Tài liệu Dự án & Hồ sơ Kỹ thuật

| Tài liệu | Nội dung chính |
|---|---|
| **Sơ đồ Kiến trúc** | [ARCHITECTURE.md](ARCHITECTURE.md) · [docs/architecture_diagram.md](docs/architecture_diagram.md) (4 sơ đồ Mermaid chuẩn hóa) |
| **Đặc tả & Thiết kế** | [docs/SPEC_AND_DESIGN.md](docs/SPEC_AND_DESIGN.md) · [docs/WIREFRAME_UI_FLOW.md](docs/WIREFRAME_UI_FLOW.md) · [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) |
| **Tài liệu Kiểm thử** | [docs/TESTING.md](docs/TESTING.md) · [eval/PRODUCTION_READINESS.md](eval/PRODUCTION_READINESS.md) |
| **Khảo sát Người dùng Thật** | [docs/USER_SURVEY_REPORT.md](docs/USER_SURVEY_REPORT.md) (`n=6`, `~223 CV`, chất lượng AI `4.00/5`, `NPS +33.3`, `100%` muốn dùng tiếp) |
| **Báo cáo Eval LLM thật** | [Eval Vòng 1 (17/17 đạt)](eval/results/screening/20261204_142502_llm/report.md) · [Eval Vòng 2 (11/12 đạt)](eval/results/interview_round2/REPORT.md) · [Cost & Performance](eval/results/cost_performance/20261204_142926/report.md) |
| **Nhật ký & Quyết định (ADR)** | [JOURNAL.md](JOURNAL.md) (Nhật ký 4 tuần) · [WORKLOG.md](WORKLOG.md) (Nhật ký công việc + ADR) |

---

## Live URL & Tài liệu Trình bày

- **Live URL (Production):** http://c5-app-t113.mapmate.io.vn *(Vercel Frontend + AWS EC2 Backend + Neon PostgreSQL + Cloudflare R2)*
- **Video Demo (`1p19s`):** [presentation/video_demo.mp4](presentation/video_demo.mp4) · [Xem trên Google Drive](https://drive.google.com/file/d/1DO7Wx7Pzzcu_0650mVHHBMNFmDh9y4Um/view?usp=drivesdk) *(bản walkthrough kỹ thuật toàn trình `5p50s`: [Google Drive](https://drive.google.com/file/d/1y3npQOWBt_aLno98Gc-W1oyh9MrTr3Id/view?usp=drivesdk))*
- **Pitch Deck:** [presentation/pitch_deck.pptx](presentation/pitch_deck.pptx) · [Xem trên Google Slides](https://docs.google.com/presentation/d/1qjdi_jhYcpe403hf9xiHVJANEllTKyib/edit?usp=drivesdk&ouid=117403473489855920675&rtpof=true&sd=true)

---

## Vấn đề (Problem)

- **Ai gặp:** Recruiter, HR Manager và bộ phận vận hành Back Office xử lý hàng trăm CV mỗi đợt tuyển dụng.
- **Điểm nghẽn thực tế:**
  - Đọc CV đa định dạng (PDF text, PDF scan, DOCX, ảnh chứng chỉ) và đối chiếu từng tiêu chí JD tốn nhiều giờ, thiếu chuẩn thống nhất giữa các người duyệt.
  - Lộ thông tin cá nhân (tên, giới tính, SĐT, email, ảnh đại diện) trước khi chốt gây thiên kiến và rủi ro bảo mật dữ liệu; thiếu dấu vết kiểm toán ai đã mở liên hệ.
  - Chuẩn bị Phỏng vấn Vòng 2 thủ công, câu hỏi chung chung; tính lương Gross↔Net/Thuế TNCN/BHXH dễ sai số.
- **Hạn chế của cách làm cũ:** ATS lọc từ khóa bỏ sót ứng viên phù hợp và không giải thích được lý do; đưa CV trực tiếp vào LLM làm lộ PII và AI tự tính điểm dễ ảo giác.

---

## Giải pháp Toàn trình (6 Phân hệ + Admin Console)

| # | Phân hệ / Luồng | Chức năng chính | AI Agent làm gì / Code Python làm gì |
|---|---|---|---|
| 1 | **UC-02** Đợt tuyển dụng & JD | Tạo đợt, tải JD (`PDF`/`DOCX`/`TXT`), 2 chế độ chấm (`Experienced` 40/30/15/15 & `OJT / Fresher` 40/5/30/25), tự động khóa JD khi có CV và tự đóng đợt quá hạn | `gpt-4o-mini` + LangChain Structured Output đối chiếu thư viện JD chuẩn (`pgvector` `1536d`); số năm KN/GPA/chứng chỉ lấy bằng Regex; tự lùi rule-based khi offline |
| 2 | **Batch CV, OCR & Batch Context** | Upload tối đa `100` file (`PDF`/`DOCX`/Ảnh/`ZIP`), tự ghép chứng chỉ, thêm điều kiện lọc `Batch Context` (`Soft`/`Strict`) xử lý nền qua `screening_worker` | **Hybrid OCR** (`Tesseract vie+eng` → `OpenAI Vision` fallback); `PyMuPDF` che đen vĩnh viễn PII + hyperlink + ảnh; kiểm duyệt 2 lớp chống ReDoS/injection |
| 3 | **Sàng lọc 2 giai đoạn (LangGraph)** | Đồ thị 6 nút (`src/agents/screening_graph.py`): loại cứng Stage 1 → truy vấn RAG → chấm 4 chiều → kiểm chứng trích dẫn → tự sửa 1 vòng | Stage 1 Hard Gates (`0` token LLM) + Python đối chiếu từng câu trích dẫn CV; **điểm tổng & verdict 100% do code Python tính** |
| 4 | **Blind Shortlist & HITL** | Bắt buộc hiển thị mã ẩn danh `CAND-xxxx`, xem PDF đã che PII song song XAI 4 chiều; **Recruiter (Maker)** đề xuất → **HR Manager (Checker)** chốt Final Gate | Lưu lịch sử duyệt `hitl_reviews` với Optimistic Locking (`version`) |
| 5 | **UC-09, UC-22 & UC-08** Vòng 2 | Chốt `FINAL_SHORTLISTED` → `interview_worker` sinh lộ trình `45p` + `5–8 câu hỏi` theo `ManagerPreference`; mở PII Vault; tính lương & gửi thư mời `.ics` | `gpt-4o` sinh câu hỏi có kiểm chứng nguyên văn; PII mã hóa **AES-256-GCM** (ghi audit `PII_UNMASK`); tính Gross↔Net bằng `Decimal` VN `2026`; xuất PDF (`reportlab`) & gửi Email `.ics` |
| 6 | **Admin Console** (`/admin/*`) | Tách biệt hoàn toàn cho `admin`: cấp tài khoản nội bộ (tắt đăng ký công khai), quản trị mẫu JD `pgvector`, theo dõi telemetry & hóa đơn OpenAI | RBAC nghiêm ngặt (`require_admin`), tìm kiếm tương đồng cosine trên `pgvector`, đồng bộ chi phí từ `/v1/organization/costs` |

Nguyên tắc bất biến xuyên suốt (chi tiết ở [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md)):
**No LLM Arithmetic** · **Zero PII to LLM** · **CV/JD/Batch Context là dữ liệu không tin cậy** · **Con người giữ quyền quyết định cuối (HITL)**.

---

## Tech Stack

| Layer | Technology |
|---|---|
| **AI & RAG** | OpenAI API (`gpt-4o-mini` JD & Screening, `gpt-4o` Interview & Vision OCR, `text-embedding-3-small`), LangChain Structured Output, LangGraph 6-Node StateGraph, `pgvector` (`1536d`) |
| **OCR & Tài liệu** | Hybrid OCR (`Tesseract` + `OpenAI Vision`), `PyMuPDF` (bóc tách & che đen PDF vĩnh viễn), `python-docx`, `reportlab` + Noto Sans (PDF tiếng Việt), `.ics` iCalendar builder |
| **Backend** | Python `3.12`, FastAPI (`/api` & `/api/v1`), Pydantic v2, SQLAlchemy 2.0 Async (`asyncpg`), Alembic (`8` revisions) |
| **Durable Workers** | `screening_worker` & `interview_worker` dùng hàng đợi PostgreSQL (`FOR UPDATE SKIP LOCKED`, cô lập `worker_queue_scope`), nhúng lifespan hoặc chạy độc lập |
| **Bảo mật** | JWT + Refresh Token (`HttpOnly` cookie), `bcrypt`, Google OAuth, RBAC 3 vai trò (`recruiter`, `hr_manager`, `admin`), `AES-256-GCM` PII Vault, Anti-Prompt Injection & Anti-ReDoS |
| **Frontend** | React `19`, Vite `8`, TypeScript, TanStack Query, React Router (code-split lazy routes), `react-hook-form` + Zod, `shadcn/ui`, Tailwind CSS `4` |
| **Lưu trữ & Hạ tầng** | PostgreSQL (Neon + `pgvector`), Cloudflare R2 / MinIO S3-compatible, Docker multi-stage, Caddy, Vercel, AWS EC2 (`scripts/deploy_ec2.sh`), GitHub Actions CI |

---

## Kiến trúc

Sơ đồ đầy đủ (System Component, End-to-End Flow, LangGraph 6-Node, PII Security Boundary): [docs/architecture_diagram.md](docs/architecture_diagram.md) · Tổng quan: [ARCHITECTURE.md](ARCHITECTURE.md) · Đặc tả chi tiết: [docs/SPEC_AND_DESIGN.md](docs/SPEC_AND_DESIGN.md).

```mermaid
flowchart LR
  JD["UC-02 JD + RAG pgvector"] --> P["jd_ai_parser (gpt-4o-mini + Regex)"]
  P --> C[("job_descriptions")]
  CV["Batch CV / ZIP / Ảnh"] --> SW["screening_worker + Hybrid OCR"]
  SW --> RED["PyMuPDF che PII → R2 / MinIO"]
  SW --> VLT[("candidate_pii_vault AES-256-GCM")]
  SW --> LG["LangGraph 6-Node (Hard Gate + LLM + Verify + Python Score)"]
  LG --> SC[("screenings (Blind CAND-xxxx)")]
  SC --> H{"HITL Maker → Checker"}
  H -->|FINAL_SHORTLISTED| J[("interview_generation_jobs")]
  J --> IW["interview_worker (gpt-4o + Grounding)"]
  IW --> V2["Vòng 2: Mở PII + Audit · Gross↔Net Decimal · PDF & Email .ics"]
  ADM["Admin Console (/admin)"] -. Users · RAG · AI Costs .-> C
```

---

## Quick Start

Yêu cầu: Python **3.12**, Node.js **20+** (CI dùng `22`), PostgreSQL hỗ trợ **pgvector** (Neon dùng chung hoặc Docker local), `Tesseract OCR` (khuyến nghị cho CV scan), khóa `OPENAI_API_KEY`.

### 1. Backend

```powershell
git clone https://github.com/AI20K-Build-Phase-Cohort-5/P-113.git
cd P-113
py -3.12 -m venv .venv
.\.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env              # điền giá trị thật — KHÔNG commit .env

alembic upgrade head                # lưu ý: kiểm tra DB đích trước khi chạy
python scripts/seed_admin.py        # tạo tài khoản Admin mặc định
python scripts/seed_hr_manager.py   # tạo tài khoản HR Manager mặc định
uvicorn src.main:app --reload --port 8000
```

Swagger UI: <http://localhost:8000/docs> · Health check: `GET /health`.

### 2. Chạy Worker độc lập (tùy chọn khi tắt embedded worker)

Mặc định FastAPI lifespan bật sẵn `EMBEDDED_SCREENING_WORKER=true` và `INTERVIEW_EMBEDDED_WORKER=true`. Để chạy process worker tách riêng:

```powershell
python -m src.workers.screening_worker
python -m src.workers.interview_worker
```

### 3. Frontend

```powershell
cd P-113-frontend
npm ci
copy .env.example .env            # VITE_API_URL, VITE_GOOGLE_CLIENT_ID
npm run dev                       # http://localhost:5173
```

### 4. Docker (Backend + Postgres pgvector + Frontend Caddy)

```bash
docker compose --env-file .env.docker up --build
```

---

## Biến môi trường chính

Danh sách đầy đủ tại [.env.example](.env.example).

| Biến | Ví dụ / Mặc định | Ý nghĩa |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://...` | PostgreSQL + `pgvector` (Neon cần SSL) |
| `OPENAI_API_KEY`, `OPENAI_BASE_URL` | `sk-...`, *(trống)* | API LLM; trống → JD/CV chạy fallback rule-based |
| `MODEL_CLASSIFY` / `MODEL_GENERATE` / `MODEL_JUDGE` | `gpt-4o-mini` / `gpt-4o` / `gpt-4o-mini` | Điều phối model theo tác vụ |
| `ALLOW_PUBLIC_REGISTRATION` | `false` | Khóa đăng ký công khai, chỉ Admin tạo user |
| `WORKER_QUEUE_SCOPE` | *(tự theo `APP_ENV`)* | Cô lập hàng đợi `screening_worker` giữa `prod` và `dev` |
| `OCR_ENABLED`, `OCR_ENGINE`, `OCR_VISION_FALLBACK` | `true`, `auto`, `true` | Bật Hybrid OCR (`Tesseract` + `OpenAI Vision`) |
| `RAG_ENABLED`, `RAG_EMBEDDING_MODEL`, `RAG_TOP_K` | `true`, `text-embedding-3-small`, `3` | RAG Standard JD trên `pgvector` (`1536d`) |
| `S3_ENDPOINT_URL`, `S3_BUCKET_RESUMES`, `S3_USE_SSL` | Cloudflare R2 / MinIO | Lưu trữ CV gốc & bản PDF ẩn danh |
| `INTERVIEW_ENABLED`, `INTERVIEW_PII_MODE`, `INTERVIEW_KEYS_JSON` | `true`, `vault`, `{"v1":"..."}` | Bật Vòng 2 + khóa AES-256-GCM cho PII Vault |
| `AI_MONTHLY_BUDGET_USD`, `OPENAI_ADMIN_API_KEY` | `50.0`, `sk-admin-...` | Ngưỡng cảnh báo chi phí & đồng bộ OpenAI Billing |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | `587` | Gửi thư mời phỏng vấn kèm file `.ics` |

---

## API Endpoints

Mount song song ở `/api` và `/api/v1` (mọi lỗi trả `{code, message, request_id}`).

| Nhóm | Method & Path chính | Mô tả |
|---|---|---|
| **Hệ thống** | `GET /health` · `GET /health/ready` | Kiểm tra dịch vụ & kết nối DB |
| **Auth** | `POST /auth/login` · `/google` · `/refresh` · `/logout` · `/logout-all` · `GET /auth/me` · `POST /auth/register` *(tắt khi prod)* | Xác thực JWT + Refresh cookie + RBAC |
| **UC-02 Đợt tuyển** | `GET /campaigns/scoring-modes` · `POST /campaigns/jd/preview` · `CRUD /campaigns` · `PUT /campaigns/{id}/jd` | Quản lý đợt, bóc tách JD AI + RAG, khóa JD |
| **Batch CV & OCR** | `POST /campaigns/{id}/resumes/batch` · `GET .../resumes/batches` · `GET .../resumes/batches/{bid}` | Upload hàng loạt, Batch Context, theo dõi worker |
| **Sàng lọc & HITL** | `GET .../screenings` · `/{sid}` · `/passed-cv` · `/export` · `/original-file` · `/candidates/{cid}/document-url` · `POST .../propose` · `/bulk-propose` · `/auto-shortlist` · `/override-draft` · `/override-decision` · `/final-decision` · `/bulk-final-decision` | Blind Shortlist, PDF ẩn danh pre-signed URL, Maker–Checker & lịch sử duyệt |
| **Vòng 2 & PII Vault** | `GET /campaigns/{id}/interviews` · `POST .../pii/reveal` · `GET/PATCH .../interview/plan` · `GET/PUT .../interview/preferences` · `POST .../interview/generations` · `/activate` · `GET /interviews/compensation-policies` · `POST .../compensation/calculate` · `POST .../export` | Mở PII có audit, sinh/sửa câu hỏi AI, tính lương Decimal VN 2026, xuất PDF/MD |
| **Email & Lịch `.ics`** | `GET/POST /screenings/{sid}/interview-slots` · `POST /interviews/{id}/email-drafts` · `POST /email-drafts/send-stateless` · `GET/PATCH .../email-drafts/{did}` · `/send` · `GET/POST /email-templates` | Quản lý slot, mẫu email, preview & gửi thư mời kèm file `.ics` |
| **Admin Console** | `GET /admin/overview` · `GET/POST/PATCH /admin/users` · `POST .../reset-password` · `CRUD /admin/rag/templates` · `POST /admin/rag/reindex` · `/search-test` · `GET /admin/ai-costs/summary` · `/logs` · `/openai-keys` · `POST /openai-billing-config` | Quản trị người dùng, thư viện RAG `pgvector`, telemetry & OpenAI Billing (`admin` only) |
| **Agent Harness** | `POST /v1/chat` · `/v1/chat/resume` · `GET /v1/status` | Đồ thị ReAct mẫu của template |

---

## Kiểm thử & Chất lượng

Chi tiết đầy đủ chiến lược, số liệu và kịch bản UAT xem tại [docs/TESTING.md](docs/TESTING.md).

```powershell
# Lint Python (0 lỗi)
.\.venv\Scripts\python.exe -m ruff check src/ tests/

# Chạy 375 test offline (Services, Agents, Guardrails, Eval scripts — đã xác minh PASS)
.\.venv\Scripts\python.exe -m pytest tests/test_services/ tests/test_agents/ tests/test_eval_scripts.py -q

# Chạy toàn bộ 410 test tích hợp trên PostgreSQL pgvector (như GitHub Actions CI)
pytest tests/ -v --tb=short

# Kiểm tra Frontend TypeScript & Build
cd P-113-frontend; npx tsc --noEmit; npm run build
```

- **Bộ test tự động:** `34` tệp `test_*.py` (`410` test cases collected); nhóm offline/service/agent (`tests/test_services/`, `tests/test_agents/`, `tests/test_eval_scripts.py`) đạt **`375/375 passed`** (`2026-12-12`).
- **AI Evaluation Vòng 1 (LLM thật `gpt-4o-mini`):** **17/17 ngưỡng đạt**, `pii_leak_rate = 0%`, `injection_resistance = 100%`, `evidence_grounding_rate = 98.2%`, chi phí **`$0.00047 / CV`** ([chi tiết](eval/PRODUCTION_READINESS.md)).
- **AI Evaluation Vòng 2 (LLM thật `gpt-4o`):** **11/12 case PASS** ổn định qua 3 lần chạy ([chi tiết](eval/results/interview_round2/REPORT.md)).

---

## Cấu trúc Thư mục

```text
src/
  main.py                     FastAPI app, lifespan workers, CORS/GZip, error handlers
  config.py                   Settings hệ thống · interview_config.py: cấu hình Vòng 2
  api/                        auth · campaigns · screenings · interviews · interview_emails · admin · routes
  agents/                     screening_graph.py (6-node) · interview_graph.py · guardrails.py · graph.py
  services/                   jd_ai_parser, jd_rag_service, ocr_service, pdf_redactor, pii_vault,
                              screening_worker_service, hitl_service, compensation_calculator,
                              interview_planner, interview_export, ics_builder, ai_usage_service, ...
  workers/                    screening_worker.py · interview_worker.py
  models/ · schemas/ · security/ · db/
alembic/versions/             8 database migrations (schema V1..V2, RAG pgvector, queue, AI usage, batch context)
prompts/                      System prompts (jd_extraction, interview_planner, safeguards, ...)
tests/                        34 file test (410 test cases: test_api, test_services, test_agents, test_auth, ...)
eval/                         Dataset & kết quả eval Vòng 1, Vòng 2, Cost & Performance
P-113-frontend/src/           React 19 SPA (15 pages gồm Admin Console tách biệt, lazy routes)
docs/                         architecture_diagram.md · SPEC_AND_DESIGN.md · TESTING.md · USER_SURVEY_REPORT.md · WIREFRAME_UI_FLOW.md · guide/
presentation/                 pitch_deck.pptx · video_demo.mp4 · README.md
scripts/                      seed_admin.py · seed_hr_manager.py · seed_standard_jds.py · deploy_ec2.sh · hooks
```

---

## Deliverables Checklist

- [x] **Source Code** (`src/`, `P-113-frontend/`, CI `.github/workflows/ci.yml`)
- [x] **README.md** (Cập nhật tổng thể hệ thống)
- [x] **Architecture Diagram** ([ARCHITECTURE.md](ARCHITECTURE.md), [docs/architecture_diagram.md](docs/architecture_diagram.md))
- [x] **Tài liệu Đặc tả & Thiết kế** ([docs/SPEC_AND_DESIGN.md](docs/SPEC_AND_DESIGN.md), [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md))
- [x] **Tài liệu Kiểm thử & Evaluation Evidence** ([docs/TESTING.md](docs/TESTING.md), [eval/PRODUCTION_READINESS.md](eval/PRODUCTION_READINESS.md))
- [x] **Weekly Logs (Journal & Worklog)** ([JOURNAL.md](JOURNAL.md), [WORKLOG.md](WORKLOG.md))
- [x] **Live URL** (http://c5-app-t113.mapmate.io.vn)
- [x] **Video Demo** ([presentation/video_demo.mp4](presentation/video_demo.mp4) · [Google Drive](https://drive.google.com/file/d/1DO7Wx7Pzzcu_0650mVHHBMNFmDh9y4Um/view?usp=drivesdk))
- [x] **Pitch Deck** ([presentation/pitch_deck.pptx](presentation/pitch_deck.pptx) · [Google Slides](https://docs.google.com/presentation/d/1qjdi_jhYcpe403hf9xiHVJANEllTKyib/edit?usp=drivesdk&ouid=117403473489855920675&rtpof=true&sd=true))
- [x] **AI Logs** (Đã đồng bộ lên hệ thống + archive `.ai-log/archive/`)

---

## Team

| Thành viên | Tài khoản GitHub | Phụ trách chính |
|---|---|---|
| **Nguyễn Thanh Tùng** | `thanhtung578804` | Schema/Migrations, Auth & RBAC, Batch CV + Hybrid OCR + Worker Queue, RAG `pgvector`, Admin Console, Frontend Architecture |
| **Thành Tô Minh** | `thanh211124` / `thanhtmhe186559` | UC-02 Đợt tuyển dụng & JD AI Parser, Kiểm tra chứng chỉ, AI Evaluation Vòng 1 & Production Readiness |
| **Nguyễn Mạnh Quyền** | `manhquyenkma` | Blind Shortlist Grid, Side-by-Side XAI, HITL Maker–Checker (US-15..18), Email Interview stateless flow |
| **Minh** | `minh17023` | Vòng 2: UC-09 PII Vault AES-GCM, UC-22 Kế hoạch phỏng vấn & ManagerPreference, UC-08 Lương Gross↔Net Decimal & Xuất PDF |

---

## License

MIT — xem [LICENSE](LICENSE).
