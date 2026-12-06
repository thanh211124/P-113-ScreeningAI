# P-113 ScreeningAI (BO-01)

> Recruiter mất nhiều giờ đọc CV thủ công và chuẩn bị phỏng vấn rời rạc → **ScreeningAI** dùng AI bóc tách JD,
> sàng lọc CV ẩn danh có giải thích, để HR duyệt (Human-in-the-Loop), rồi tự sinh kế hoạch phỏng vấn Vòng 2 cá nhân hoá
> — dành cho **Recruiter và HR Manager** ở bộ phận Back Office doanh nghiệp.

Xây trên AI20K Agent Template (VinUni). Hướng dẫn gốc của template: [docs/guide/](docs/guide/).

## Vấn đề (Problem)

- **Ai gặp**: Recruiter / HR Manager phải xử lý hàng trăm CV cho mỗi đợt tuyển dụng.
- **Đau ở đâu**:
  - Đọc CV thủ công, đối chiếu từng yêu cầu JD (kỹ năng bắt buộc, số năm kinh nghiệm, chứng chỉ, nghiệp vụ ngành) → chậm và không nhất quán giữa các người duyệt.
  - Thông tin cá nhân (tên, giới tính, trường…) gây thiên kiến khi chấm; nhưng sau khi chốt lại cần mở ra để liên hệ — thường không có dấu vết ai đã xem.
  - Chuẩn bị phỏng vấn Vòng 2 làm tay: câu hỏi chung chung, không bám điểm yếu của từng ứng viên; tính lương Gross/Net/thuế/BHXH bằng Excel dễ sai.
- **Vì sao giải pháp hiện tại chưa đủ**: ATS lọc theo từ khoá bỏ sót ứng viên phù hợp, không giải thích lý do; dùng ChatGPT trực tiếp thì lộ PII, LLM tự tính điểm/tính lương không kiểm chứng được.

## Giải pháp (Solution)

| # | Luồng | Mô tả | AI làm gì / code làm gì |
|---|---|---|---|
| 1 | **UC-02** Đợt tuyển dụng + JD | Tạo đợt, tải JD (PDF/DOCX/TXT), AI bóc 4 nhóm tiêu chí Vòng 1: Kỹ năng · Kinh nghiệm & Dự án · Học vấn & Chứng chỉ · Domain | LLM trích xuất có căn cứ (grounding); số năm/GPA/điểm chứng chỉ lấy bằng regex; lùi về rule-based khi không có key |
| 2 | **Sàng lọc CV** Vòng 1 | Upload CV hàng loạt (file lẻ / ZIP), tách PII → văn bản ẩn danh, chấm 2 giai đoạn | Stage 1 hard gates bằng Python; Stage 2 LLM chấm ngữ nghĩa 4 chiều + trích dẫn; **điểm tổng do Python tính** |
| 3 | **Shortlist & HITL** (UC-13, US-15..18) | Blind Shortlist Grid, XAI so sánh song song, Recruiter đề xuất (Maker) → HR Manager chốt Final Gate (Checker) | Chế độ ẩn danh bắt buộc trước Final Shortlist; lịch sử duyệt trong `hitl_reviews` |
| 4 | **UC-09** Mở khoá PII có Audit Log | Sau Final Shortlist mới được mở họ tên/email/SĐT để liên hệ | PII mã hoá AES-256-GCM trong vault; mỗi lần mở ghi `PII_DE_ANONYMIZED` (eventType `PII_UNMASK`) vào `audit_logs` |
| 5 | **UC-22** Kế hoạch phỏng vấn Vòng 2 | Chốt Final Shortlist → tự động sinh lộ trình 45 phút + 5–8 câu hỏi cá nhân hoá xoáy vào kỹ năng thiếu / điểm lệch | Event trigger qua outbox + worker; LLM chỉ đọc CV ẩn danh; mọi trích dẫn phải có nguyên văn trong CV/JD, không thì từ chối |
| 6 | **UC-08** Khai thác kế hoạch & đãi ngộ | Recruiter sửa bộ câu hỏi (có version, chống ghi đè), tính Gross↔Net/Thuế TNCN/BHXH, xuất phiếu PDF/Markdown | Tính lương bằng `Decimal` theo policy VN 2026 (không dùng LLM); xuất PDF tiếng Việt, kèm PII chỉ khi có lý do + audit |

Nguyên tắc xuyên suốt (chi tiết ở [CLAUDE.md](CLAUDE.md)):
**No LLM arithmetic** (điểm, năm kinh nghiệm, lương đều do code tính) · **Không gửi PII cho LLM** · **CV/JD là dữ liệu, không phải chỉ dẫn** (chống prompt injection) · **Con người quyết định cuối** (HITL).

## Target User

- **Primary — Recruiter (Maker)**: tạo đợt, upload CV, đề xuất shortlist, chuẩn bị và xuất phiếu phỏng vấn.
- **Secondary — HR Manager (Checker)**: duyệt Final Gate, mở PII có kiểm soát, kiểm tra ngân sách lương.
- Admin: quản trị, xem toàn bộ đợt.

## Tech Stack

| Layer | Technology |
|---|---|
| AI | OpenAI-compatible API (`gpt-4o-mini` bóc JD, `gpt-4o` sinh kế hoạch phỏng vấn), LangChain structured output, LangGraph agent harness |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 async + asyncpg, Alembic |
| Worker | Outbox table + leased worker (`src/workers/interview_worker.py`), retry/backoff, idempotency key |
| Bảo mật | JWT + refresh token (cookie), bcrypt, Google OAuth, AES-256-GCM (`cryptography`) cho PII vault |
| Frontend | React 19 + Vite + TypeScript, TanStack Query, react-hook-form + zod, shadcn/ui, Tailwind 4 |
| Lưu trữ | PostgreSQL (Neon), Object storage S3-compatible (Cloudflare R2 / MinIO) cho file CV |
| Xuất file | reportlab + font Noto Sans (PDF tiếng Việt) |
| DevOps | Docker multi-stage, docker-compose, GitHub Actions (ruff + pytest) |

## Kiến trúc

Sơ đồ đầy đủ (components + data flow): [docs/architecture_diagram.md](docs/architecture_diagram.md) · Mô tả: [ARCHITECTURE.md](ARCHITECTURE.md).

```mermaid
flowchart LR
  JD[JD file/text] --> P[JD parser<br/>rule-based + LLM + grounding]
  P --> C[(job_descriptions<br/>parsed_criteria)]
  CV[CV / ZIP] --> A[cv_parser<br/>tách PII → anonymized_text]
  A --> S3[(R2 / MinIO)]
  A --> G[Stage 1 hard gates<br/>Python]
  G -->|pass| L[Stage 2 LLM chấm<br/>trên văn bản ẩn danh]
  L --> SC[(screenings<br/>điểm do Python tính)]
  SC --> H{HITL<br/>Recruiter đề xuất → HR chốt}
  H -->|FINAL_SHORTLISTED| J[(interview_generation_jobs<br/>outbox)]
  J --> W[interview_worker<br/>LLM + grounding check]
  W --> PL[(plan revisions<br/>có version)]
  H --> V[PII vault AES-GCM<br/>reveal + audit_logs]
  PL --> E[Recruiter sửa · tính Gross/Net · xuất PDF/MD]
```

## Quick Start

Yêu cầu: Python **3.12**, Node.js 20+, một PostgreSQL (Neon của nhóm hoặc local), key OpenAI (tuỳ chọn — không có key
thì JD parser tự lùi về rule-based, nhưng sinh kế hoạch phỏng vấn cần key).

### 1. Backend

```powershell
git clone https://github.com/AI20K-Build-Phase-Cohort-5/P-113.git
cd P-113
py -3.12 -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # rồi điền giá trị thật (xin nhóm) — KHÔNG commit .env

alembic upgrade head              # DB dùng chung (Neon): báo nhóm trước khi chạy
uvicorn src.main:app --reload --port 8000
```

Swagger: <http://localhost:8000/docs> · Health check: `GET /health`.
Chỉ chạy **1** backend trên cổng 8000 (`netstat -ano | findstr ":8000"`).

### 2. Worker sinh kế hoạch phỏng vấn (UC-22)

Worker là process riêng, chạy song song với backend (docker-compose hiện chưa có service worker):

```powershell
python -m src.workers.interview_worker                                   # chạy liên tục
python -m src.workers.interview_worker --once --screening-id <uuid>       # xử lý 1 hồ sơ để debug
```

Bật PII vault cho dữ liệu cũ (mặc định dry-run, chỉ ghi khi có `--apply`):

```powershell
python scripts/backfill_interview_pii.py                 # xem trước
python scripts/backfill_interview_pii.py --apply --limit 200
```

### 3. Frontend

```powershell
cd P-113-frontend
npm ci
copy .env.example .env            # VITE_API_URL, VITE_GOOGLE_CLIENT_ID
npm run dev                       # http://localhost:5173 — Vite proxy /api → :8000
```

### 4. Docker (toàn bộ stack + Postgres local)

```bash
docker compose --env-file .env.docker up --build   # cần POSTGRES_PASSWORD, JWT_SECRET trong .env.docker
# → http://localhost:8080
```

## Biến môi trường

Chỉ là **giá trị mẫu** — giá trị thật lấy từ nhóm. Danh sách đầy đủ: [.env.example](.env.example).

| Biến | Ví dụ | Ý nghĩa |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://user:pass@host/db?sslmode=require` | PostgreSQL (Neon cần SSL) |
| `CORS_ORIGINS` | `http://localhost:5173` | Origin frontend |
| `OPENAI_API_KEY` | `sk-...` | Key LLM; trống → JD parser chạy rule-based |
| `OPENAI_BASE_URL` | *(trống)* | Proxy OpenAI-compatible (OpenRouter…), trống = OpenAI |
| `MODEL_CLASSIFY` / `MODEL_GENERATE` / `MODEL_JUDGE` | `gpt-4o-mini` / `gpt-4o` / `gpt-4o-mini` | Model bóc JD & chấm / sinh kế hoạch / judge |
| `JWT_SECRET` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` | Ký access token |
| `JWT_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | `150`, `7` | Thời hạn token |
| `REFRESH_COOKIE_SECURE` | `false` (dev) / `true` (prod) | Cookie refresh chỉ qua HTTPS |
| `GOOGLE_CLIENT_ID` | `xxx.apps.googleusercontent.com` | Đăng nhập Google (tuỳ chọn) |
| `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` | `https://<account>.r2.cloudflarestorage.com`, … | Lưu file CV gốc |
| `S3_BUCKET_RESUMES`, `S3_REGION`, `S3_USE_SSL` | `p-113-resumes`, `auto`, `true` | |
| `MAX_CV_BATCH_SIZE`, `MAX_CV_FILE_SIZE_MB`, `MAX_JD_FILE_SIZE_MB`, `CV_PARSE_CONCURRENCY` | `100`, `10`, `10`, `5` | Giới hạn upload |
| `JD_PARSER_MODE` | `auto` \| `rule_based` | Bật/tắt AI khi bóc JD |
| `JD_LLM_TIMEOUT_SECONDS`, `JD_LLM_MAX_CHARS` | `60`, `24000` | Timeout & giới hạn chi phí |
| `INTERVIEW_ENABLED` | `true` | Bật Vòng 2 (sau khi đã `alembic upgrade head`) |
| `INTERVIEW_PII_MODE` | `legacy` \| `vault` | `vault` = PII mã hoá AES-GCM, bảng `candidates` chỉ còn mã ẩn danh |
| `INTERVIEW_KEY_ID`, `INTERVIEW_KEYS_JSON` | `v1`, `{"v1":"<base64 32 byte>"}` | Key ring vault — sinh: `python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"` |
| `INTERVIEW_LLM_API_KEY`, `INTERVIEW_LLM_BASE_URL`, `INTERVIEW_LLM_MODEL` | *(trống)* | Key/model riêng cho Vòng 2; trống → dùng `OPENAI_*` + `MODEL_GENERATE`. **Key, base URL và model phải cùng một nhà cung cấp** |
| `INTERVIEW_LLM_TIMEOUT_SECONDS`, `INTERVIEW_LEASE_SECONDS`, `INTERVIEW_MAX_ATTEMPTS`, `INTERVIEW_POLL_SECONDS` | `90`, `180`, `3`, `3` | Worker: lease phải > timeout + 15 s |
| `INTERVIEW_PDF_FONT_PATH` | *(trống)* | Font PDF; trống → `src/assets/fonts/NotoSans-Regular.ttf` |

## Sample queries

Ví dụ chạy với backend local (bash; PowerShell dùng `curl.exe`). Thay `<...>` bằng ID trả về ở bước trước.

```bash
API=http://localhost:8000/api

# 1. Đăng ký + đăng nhập (recruiter) → lấy accessToken
curl -s -X POST $API/auth/register -H "Content-Type: application/json" \
  -d '{"fullName":"Recruiter Demo","email":"recruiter@example.com","password":"demo123456"}'
TOKEN=$(curl -s -X POST $API/auth/login -H "Content-Type: application/json" \
  -d '{"email":"recruiter@example.com","password":"demo123456"}' | python -c "import sys,json;print(json.load(sys.stdin)['accessToken'])")
AUTH="Authorization: Bearer $TOKEN"

# 2. Xem thử JD được AI bóc tách (không ghi DB)
curl -s -X POST $API/campaigns/jd/preview -H "$AUTH" \
  -F 'jdText=Backend Python Developer. Yêu cầu: 2 năm Python, FastAPI, PostgreSQL, Docker. Ưu tiên: Kubernetes.'

# 3. Tạo đợt tuyển dụng từ file JD
curl -s -X POST $API/campaigns -H "$AUTH" \
  -F name="Backend Python Developer" -F scoringMode=experienced -F jdFile=@jd.pdf   # file JD của bạn

# 4. Upload CV hàng loạt (file lẻ hoặc .zip) → tự ẩn danh + chấm điểm
curl -s -X POST "$API/campaigns/<campaignId>/resumes/batch" -H "$AUTH" \
  -F files=@cv_1.pdf -F files=@cv_2.docx

# 5. Xem kết quả sàng lọc (điểm, verdict, trích dẫn)
curl -s "$API/campaigns/<campaignId>/screenings" -H "$AUTH"

# 6. HR Manager chốt Final Gate → tự động tạo job sinh kế hoạch phỏng vấn (UC-22)
#    AUTH_HR = "Authorization: Bearer <token của tài khoản hr_manager>" (đăng nhập như bước 1)
curl -s -X POST "$API/campaigns/<campaignId>/screenings/<screeningId>/final-decision" -H "$AUTH_HR" \
  -H "Content-Type: application/json" -d '{"decision":"FINAL_SHORTLISTED","reason":"Đủ điều kiện phỏng vấn"}'

S=$API/campaigns/<campaignId>/screenings/<screeningId>

# 7. Xem kế hoạch phỏng vấn (state: pending → ready)
curl -s $S/interview/plan -H "$AUTH"

# 8. Mở PII để liên hệ (UC-09) — ghi audit PII_UNMASK
curl -s -X POST $S/pii/reveal -H "$AUTH" -H "Content-Type: application/json" -d '{"reason":"interview_contact"}'

# 9. Tính Gross → Net (UC-08)
curl -s -X POST $S/interview/compensation/calculate -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"direction":"gross_to_net","amount":"30000000","insuranceSalary":"10000000","region":1,"dependents":0,"calculationDate":"2026-11-22"}'
# → net 28105000, pit 845000, employerTotalCost 32150000, budgetStatus within/over/below

# 10. Xuất phiếu phỏng vấn PDF (expectedVersion = activeVersion ở bước 7)
curl -s -X POST $S/interview/export -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"format":"pdf","expectedVersion":1}' -o phieu_phong_van.pdf
```

## API Endpoints

Mount ở cả `/api` và `/api/v1`. Mọi lỗi nghiệp vụ trả `{code, message}` (tiếng Việt).

| Nhóm | Method & Path | Mô tả |
|---|---|---|
| Hệ thống | `GET /health` | Health check |
| Auth | `POST /auth/register` · `/login` · `/google` · `/refresh` · `/logout` · `/logout-all` · `GET /auth/me` | JWT + refresh cookie |
| Đợt tuyển dụng | `GET /campaigns/scoring-modes` · `POST /campaigns/jd/preview` | Chế độ chấm, xem thử JD |
| | `POST /campaigns` · `GET /campaigns` · `GET/PATCH/DELETE /campaigns/{id}` · `PUT /campaigns/{id}/jd` | CRUD đợt + thay JD |
| Sàng lọc | `POST /campaigns/{id}/resumes/batch` | Upload CV hàng loạt + chấm |
| | `GET /campaigns/{id}/screenings` · `/screenings/{sid}` · `/screenings/{sid}/original-file` · `/screenings/export` · `/screenings/passed-cv` | Kết quả, file gốc (pre-signed URL), xuất |
| HITL | `POST .../screenings/{sid}/propose` · `/override-draft` (POST/DELETE) · `/override-decision` · `/final-decision` · `/shortlist` | Maker đề xuất, Checker chốt |
| | `POST /campaigns/{id}/screenings/bulk-propose` · `/bulk-final-decision` · `/auto-shortlist` · `GET .../{sid}/hitl-history` | Thao tác hàng loạt, lịch sử |
| Vòng 2 | `GET /campaigns/{id}/interviews` | Danh sách hồ sơ đã Final Shortlist |
| | `POST .../screenings/{sid}/pii/reveal` | UC-09 mở PII + audit |
| | `GET/PATCH .../interview/plan` · `POST .../interview/generations` · `POST .../interview/plan/activate` | UC-22/UC-08 xem, sinh lại, sửa, kích hoạt bản nháp |
| | `GET /interviews/compensation-policies` · `POST .../interview/compensation/calculate` · `POST/GET .../interview/compensation/calculations` | Tính & lưu bản tính đãi ngộ |
| | `POST .../interview/export` | Xuất phiếu `pdf` / `md` (tuỳ chọn kèm PII + bản tính) |
| Agent | `POST /v1/chat` · `/v1/chat/resume` · `GET /v1/status` | LangGraph agent harness của template |

## Kiểm thử & Evaluation

```powershell
ruff check src/ tests/
pytest tests/ -q        # đặt DATABASE_URL tới Postgres LOCAL — test API ghi dữ liệu thật, không chạy trên Neon
cd P-113-frontend; npm run lint; npm run build
```

Test end-to-end Vòng 2 (API + worker + vault) cần Postgres tách riêng:
`INTERVIEW_TEST_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:55439/p113_interview_tests pytest tests/test_api/test_interview_workflow.py`.

**Eval evidence** (output thực tế, LLM thật): [eval/results/interview_round2/REPORT.md](eval/results/interview_round2/REPORT.md)
— 12 test case cho UC-09 / UC-22 / UC-08, **11/12 PASS ổn định qua 3 lần chạy**, case trượt được phân tích nguyên nhân.
Cách chạy lại: [eval/README.md](eval/README.md).

## Cấu trúc thư mục

```
src/
  main.py                 FastAPI app, mount router /api và /api/v1
  config.py               Settings chung · interview_config.py: cấu hình Vòng 2 (INTERVIEW_*)
  api/                    auth · campaigns (UC-02) · screenings (sàng lọc + HITL) · interviews (Vòng 2) · routes (agent)
  services/
    jd_parser.py, jd_ai_parser.py        Bóc tách JD rule-based + LLM có grounding
    cv_parser.py, screening_service.py   Tách PII, hard gates, chấm LLM, điểm do Python tính
    shortlist_service.py, hitl_service.py Xếp hạng, Maker–Checker, Final Gate
    pii_vault.py                         AES-256-GCM vault + audit PII_UNMASK
    interview_context.py, interview_planner.py, interview_jobs.py   Ngữ cảnh ẩn danh, gọi LLM, outbox + grounding
    compensation_calculator.py           Gross↔Net, thuế TNCN, BHXH/BHYT/BHTN (Decimal)
    interview_export.py                  Phiếu phỏng vấn Markdown / PDF
  workers/interview_worker.py            Worker xử lý job sinh kế hoạch
  models/ schemas/ security/ db/ agents/
prompts/                  jd_extraction.md, interview_planner.md, system_prompt.md, safeguards.md
alembic/ migrations/      Schema V1 + seed V2 + revision bổ sung (resume_attachments, interview workflow)
tests/                    test_api, test_services, test_agents, test_auth
eval/                     Golden dataset template + eval Vòng 2 (interview_round2/, results/)
P-113-frontend/src/       api/ hooks/ features/{auth,campaigns,screenings,interviews}/ pages/ constants/ lib/ types/
docs/                     architecture_diagram.md, guide/ (Technical Guidebook)
scripts/                  backfill_interview_pii.py, hook ghi log AI
```

## Hạn chế đã biết

- Hồ sơ có **cảnh báo bất thường** (vd. khoảng trống thời gian) hiện sinh kế hoạch phỏng vấn thất bại: LLM trích dẫn
  chính câu cảnh báo thay vì CV → guardrail grounding từ chối (xem TC12 trong [báo cáo eval](eval/results/interview_round2/REPORT.md)).
- Chính sách lương chỉ hỗ trợ năm 2026, hợp đồng lao động cư trú, tính theo tháng, VND.
- AI bóc JD đôi khi bỏ sót mục domain đặc thù (vd. PCI-DSS) → Recruiter rà lại tiêu chí trước khi mở đợt.
- `docker-compose.yml` chưa có service worker Vòng 2.

## Deliverables Checklist

- [x] Source Code (GitHub)
- [x] README.md
- [x] Architecture Diagram ([docs/architecture_diagram.md](docs/architecture_diagram.md))
- [x] AI Logs (auto-collected qua hook `.ai-log/`)
- [ ] Live URL / Deploy
- [ ] Video Demo (`presentation/`)
- [ ] Pitch Deck (`presentation/`)
- [ ] Development Journal ([JOURNAL.md](JOURNAL.md))
- [ ] Worklog ([WORKLOG.md](WORKLOG.md))
- [x] Evaluation Evidence ([eval/results/interview_round2/REPORT.md](eval/results/interview_round2/REPORT.md))

## Team

| Thành viên | Phụ trách chính | Student ID |
|---|---|---|
| Tùng (`thanhtung578804`) | Khởi tạo DB/schema, Auth, frontend base, upload & chấm CV hàng loạt | |
| Thành (`thanh211124`, `thanhtmhe186559`) | UC-02 đợt tuyển dụng + bóc tách JD bằng AI | |
| Quyền (`manhquyenkma`) | Shortlist & HITL: Blind Grid, XAI, Maker–Checker, Final Gate (US-15..18) | |
| Minh (`minh17023`) | Vòng 2: UC-09 PII vault + audit, UC-22 kế hoạch phỏng vấn, UC-08 chỉnh sửa / Gross–Net / xuất phiếu | |

## License

MIT — xem [LICENSE](LICENSE).
