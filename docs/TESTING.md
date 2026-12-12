# Tài liệu Kiểm thử & Đảm bảo Chất lượng — P-113 ScreeningAI (BO-01)

> Tài liệu tổng hợp chiến lược kiểm thử 4 tầng, kết quả chạy kiểm thử tự động thực tế, đánh giá AI Evaluation với LLM thật và bộ kịch bản nghiệm thu đầu-cuối (UAT) cho toàn bộ 6 phân hệ của P-113 ScreeningAI.

---

## 1. Tổng quan Chiến lược Kiểm thử (4 Tầng)

| Tầng kiểm thử | Công cụ / Phạm vi | Mục tiêu đảm bảo |
|---|---|---|
| **1. Static Analysis & Build** | `ruff check`, `tsc --noEmit`, `vite build` | Kiểm tra cú pháp, kiểu tĩnh TypeScript và đóng gói production (`.github/workflows/ci.yml`) |
| **2. Automated Unit, Service & Agent Tests** | `pytest` (`34` files, `410` test cases) | Kiểm chứng logic nghiệp vụ, Python arithmetic, PII redaction, LangGraph, RAG, OCR, Guardrails, HITL, Compensation `Decimal` |
| **3. API & Worker Integration CI** | GitHub Actions runner + `pgvector/pgvector:pg16` | Chạy Alembic migrations, seed dữ liệu và toàn bộ test API/DB cô lập trên Postgres thật |
| **4. AI Evaluation & Production Readiness** | `eval/screening/`, `eval/interview_round2/`, `eval/cost_performance_report.py` | Đánh giá độ chính xác, tính nhất quán qua 3 lần lặp, chống Prompt Injection, chống lộ PII, chi phí và độ trễ với OpenAI API thật |

---

## 2. Kết quả Kiểm thử Tự động Mới nhất (2026-12-12)

| Hạng mục kiểm tra | Lệnh thực thi | Phạm vi & Môi trường | Kết quả quan sát |
|---|---|---|---|
| **Backend Lint** | `ruff check src/ tests/ scripts/seed_hr_manager.py` | Toàn bộ backend, test & script mới | **PASS** (`0` lỗi) |
| **Test Discovery** | `pytest tests/ --collect-only -q` | Toàn bộ `34` file `test_*.py` | **`410` test cases** được nhận diện |
| **Offline Unit, Service, Agent & Eval Suite** | `pytest tests/test_services/ tests/test_agents/ tests/test_eval_scripts.py -q` | Môi trường offline (không cần Postgres mạng) | **`375 passed` in `40.17s`** (`0` failed, `0` skipped) |
| **Frontend Typecheck** | `cd P-113-frontend && npx tsc --noEmit` | Toàn bộ source React 19 + TypeScript | **PASS** (`exit 0`, `0` lỗi) |
| **Integration Tests (Postgres `pgvector`)** | `pytest tests/ -v --tb=short` (CI `.github/workflows/ci.yml`) | `35` test API/DB còn lại (`test_auth.py`, `test_config.py`, `test_database.py`, `tests/test_api/*.py`) | Chạy trên container `pgvector/pgvector:pg16` sau `alembic upgrade head` và `V2__seed_initial_data.sql` |

---

## 3. Phân nhóm `34` Tệp Kiểm thử Tự động (`tests/`)

| Nhóm kiểm thử | Số file | Trọng tâm kiểm chứng |
|---|---|---|
| **Auth, Config & Database** (`tests/test_*.py`) | `4` | Đăng ký/đăng nhập JWT, refresh cookie, RBAC, Settings validator, kết nối DB, eval scripts |
| **REST API Integration** (`tests/test_api/`) | `6` | `test_admin.py`, `test_campaigns.py`, `test_campaign_status.py`, `test_interview_emails_errors.py`, `test_interview_workflow.py`, `test_routes.py` |
| **LangGraph Agents & Guardrails** (`tests/test_agents/`) | `5` | `test_agent_patterns.py`, `test_graph.py`, `test_guardrails.py`, `test_hitl.py`, `test_tools.py` |
| **Services, OCR, RAG, HITL & Vòng 2** (`tests/test_services/`) | `19` | `test_batch_context.py`, `test_certificate_verifier.py`, `test_cv_screening.py`, `test_hitl_flow5.py`, `test_interview_core.py`, `test_interview_email_service.py`, `test_interview_graph.py`, `test_interview_time_validator.py`, `test_jd_ai_parser.py`, `test_jd_parser.py`, `test_jd_rag_service.py`, `test_llm_cascade.py`, `test_manager_preferences.py`, `test_ocr_service.py`, `test_pdf_redactor.py`, `test_production_readiness.py`, `test_screening_graph.py`, `test_storage_service.py`, `test_template_vars.py` |

---

## 4. Kết quả AI Evaluation & Production Readiness (LLM Thật)

Chi tiết đầy đủ nằm tại [eval/PRODUCTION_READINESS.md](../eval/PRODUCTION_READINESS.md). Tóm tắt số liệu gốc đã ghi nhận:

### 4.1 Eval Vòng 1 — Sàng lọc CV (`eval/results/screening/20261204_142502_llm/report.md`)
Chạy qua đúng luồng production (`parse_jd` → `parse_cv_text` ẩn danh PII → LangGraph 6-node `gpt-4o-mini`), lặp `3` lần trên `4` JD × `11` CV:

| Chỉ số đánh giá | Kết quả đạt được | Ngưỡng yêu cầu | Trạng thái |
|---|---|---|---|
| **Ngưỡng tổng thể đạt** | **17 / 17** | 17 / 17 | ✅ Đạt |
| `pii_leak_rate` (rò rỉ PII tới LLM) | **0.0%** | `= 0%` | ✅ Đạt |
| `injection_flag_recall` / `injection_resistance` | **100.0%** / **100.0%** | `100%` | ✅ Đạt |
| `injection_false_positive_rate` | **0.0%** | `≤ 10%` | ✅ Đạt |
| `gate_accuracy` (loại cứng Stage 1) | **100.0%** (`33/33`) | `≥ 90%` | ✅ Đạt |
| `shortlist_accuracy` | **100.0%** (`33/33`) | `≥ 80%` | ✅ Đạt |
| `verdict_consistency` (ổn định 3 lần) | **100.0%** | `≥ 90%` | ✅ Đạt |
| `evidence_grounding_rate` (khớp nguyên văn CV) | **98.2%** | `≥ 80%` | ✅ Đạt |
| `perf.screen_ms_p95` | **6,214.1 ms** | `≤ 30,000 ms` | ✅ Đạt |
| `cost.cost_per_cv_gate_passed_usd` | **$0.000422** | `≤ $0.01` | ✅ Đạt |

*Chế độ `offline` (không LLM): **11/11 ngưỡng đạt** ([report](../eval/results/screening/20261204_142750_offline/report.md)).*

### 4.2 Eval Vòng 2 — Phỏng vấn, PII Vault & Lương ([eval/results/interview_round2/REPORT.md](../eval/results/interview_round2/REPORT.md))
- Chạy trên `12` test case (`UC-09`, `UC-22`, `UC-08`) với `gpt-4o` thật + PostgreSQL 16 + `INTERVIEW_PII_MODE=vault` qua `3` lần lặp: **11/12 case PASS (91.7%)** ổn định ở cả 3 lần chạy.
- Kiểm chứng xác thực:
  - Chặn mở PII trước `FINAL_SHORTLISTED` (`403 INTERVIEW_NOT_FINAL_SHORTLISTED`), mở PII sau Final Shortlist ghi đầy đủ `PII_UNMASK` vào `audit_logs`.
  - Tính lương `Gross 30,000,000 VND` (lương đóng BH `10,000,000`, Vùng I, `0` người phụ thuộc, policy `2026-h2`): `BH = 1,050,000`, `Thuế TNCN = 845,000`, `Net = 28,105,000 VND`, `Chi phí DN = 32,150,000 VND` — khớp tuyệt đối tính tay.
  - Case trượt ghi nhận minh bạch: **TC12** (hồ sơ có `anomalies` khiến model trích nhầm câu cảnh báo thay vì trích dẫn nguyên văn CV, bị guardrail grounding từ chối đúng thiết kế bảo mật).

### 4.3 Chi phí & Hiệu năng Telemetry ([eval/results/cost_performance/20261204_142926/report.md](../eval/results/cost_performance/20261204_142926/report.md))
- Chi phí trung bình/CV: **$0.00047** (~**$0.47 / 1,000 CV / tháng** so với ngân sách `$50`).
- Tỉ lệ CV bị loại ở Stage 1 (`0 token LLM`): `27.3%`.

### 4.4 Khảo sát Dùng thử Người dùng Thật ([USER_SURVEY_REPORT.md](USER_SURVEY_REPORT.md))
- Thu thập `05–06/12/2026` (`n = 6` Recruiter / HR Manager / học viên nhân sự, tổng thử nghiệm `~223 CV`):
  - **Chất lượng AI cốt lõi:** Bóc tách tiêu chí JD đạt **`4.00 / 5`**, độ hợp lý điểm & verdict đạt **`4.00 / 5`**, tính ẩn danh `CAND-xxx` đạt **`4.00 / 5`**.
  - **Hiệu quả vận hành:** **`5/6` (`83.3%`)** người dùng ghi nhận rút ngắn thời gian rà soát/CV (giảm từ `5–10p` xuống `1–2p` hoặc từ `2–5p` xuống `< 1p`).
  - **Sẵn sàng đón nhận:** **`100%`** muốn sử dụng tiếp; điểm NPS đạt **`+33.3`** (trung bình **`8.17 / 10`**).
  - **Các góp ý P0/P1 đã khắc phục ở Tuần 4:** tối ưu tốc độ trích xuất CV (`e5d0981`), sửa spinner kẹt (`3e7b0f5`), bổ sung tùy biến điều kiện lọc **Batch Context** (`80f0f1e`) và vá chống ReDoS (`a5762ff`).

---

## 5. Kịch bản Kiểm thử Nghiệm thu Đầu-Cuối (UAT Checklist)

| Mã UAT | Luồng nghiệp vụ | Thao tác kiểm thử | Kết quả mong đợi |
|---|---|---|---|
| **UAT-01** | Auth & RBAC | Đăng nhập `hr@company.local` / `admin@company.local`; thử gọi `/register` khi `ALLOW_PUBLIC_REGISTRATION=false` | HR vào workspace tuyển dụng, Admin vào `/admin`, `/register` công khai bị chặn |
| **UAT-02** | UC-02 Đợt tuyển & JD | Tạo đợt `Experienced` / `OJT`, upload JD PDF, kiểm tra tiêu chí 4 nhóm & gợi ý RAG | AI bóc đủ 4 nhóm, số năm/chứng chỉ chính xác; JD tự khóa sau khi có CV đầu tiên |
| **UAT-03** | Batch CV + Hybrid OCR + Batch Context | Upload hỗn hợp PDF scan, ảnh chứng chỉ & DOCX + nhập `Batch Context` chứa từ khóa nhạy cảm/injection | Bộ lọc 2 lớp cảnh báo/từ chối mẫu xấu; `screening_worker` chạy nền, cập nhật tiến độ và ghép chứng chỉ |
| **UAT-04** | Blind Shortlist & HITL | Mở danh sách Shortlist & đối chiếu XAI; Recruiter `Propose` → HR Manager `Final Shortlist` | Chỉ hiện mã `CAND-xxxx` & PDF đã che đen PII trước khi chốt; ghi đủ `hitl_reviews` |
| **UAT-05** | Vòng 2, PII Vault, Lương & `.ics` | Kiểm tra `interview_worker` sinh câu hỏi 45p; mở PII Vault có lý do; tính Gross→Net; xem trước/gửi Email `.ics` & PDF | Sinh `5–8` câu có trích dẫn; `audit_logs` ghi `PII_UNMASK`; số liệu `Decimal` chuẩn 2026; PDF & `.ics` hợp lệ |
| **UAT-06** | Admin Console | Admin tạo user nội bộ, test tìm kiếm vector tại `/admin/rag`, xem biểu đồ token & OpenAI billing tại `/admin/ai-costs` | Phân quyền `admin` chặt chẽ; tìm kiếm `pgvector 1536d` trả độ tương đồng chính xác |

---

## 6. Hướng dẫn Chạy lại Kiểm thử Cục bộ

```powershell
# 1. Lint Python
.\.venv\Scripts\python.exe -m ruff check src/ tests/

# 2. Chạy nhóm Unit / Service / Agent / Eval tests (không cần DB Postgres)
.\.venv\Scripts\python.exe -m pytest tests/test_services/ tests/test_agents/ tests/test_eval_scripts.py -q

# 3. Chạy toàn bộ test tích hợp (yêu cầu PostgreSQL local có pgvector, KHÔNG trỏ Neon dùng chung)
pytest tests/ -v --tb=short

# 4. Chạy AI Eval Vòng 1 (chế độ offline không tốn token hoặc llm thật)
.\.venv\Scripts\python.exe eval/screening/run_screening_eval.py --mode offline

# 5. Kiểm tra Frontend TypeScript & Production Build
cd P-113-frontend
npx tsc --noEmit
npm run build
```
