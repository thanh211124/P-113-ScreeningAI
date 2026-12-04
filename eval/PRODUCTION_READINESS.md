# Production Readiness — ScreeningAI (P-113 · BO-01)

> Cập nhật 2026-12-04 · nhánh `thanhDev` (trên `dfd8b06` + thay đổi trong tài liệu này).
> Phạm vi: 4 deliverable **Evaluation Metrics · Guardrails & Safety · Reliability · Cost & Performance**.
> Mọi con số dưới đây lấy từ output chạy thật, có đường dẫn tới file gốc; chạy lại được bằng lệnh ở mục cuối.

| Deliverable | Bằng chứng chính | Kết quả |
|---|---|---|
| Evaluation Metrics | [`eval/screening/`](./screening/) + [report LLM thật](./results/screening/20261204_142502_llm/report.md) + [Vòng 2](./results/interview_round2/REPORT.md) | Vòng 1: **17/17 ngưỡng đạt**, 3 lần lặp, verdict ổn định 100% · Vòng 2: 11/12 case |
| Guardrails & Safety | `src/agents/guardrails.py`, `screening_service.py`, [test](../tests/test_services/test_production_readiness.py) | 0% lộ PII · 100% CV/JD chèn chỉ dẫn bị gắn cờ · 0% gắn cờ oan |
| Reliability | timeout/retry/fallback + `/health/ready` + telemetry production | Fallback LLM 0% (eval) / 3,2% (production) · **phát hiện 2 điểm yếu thật** (mục 3.3) |
| Cost & Performance | [`eval/cost_performance_report.py`](./cost_performance_report.py) + [report production](./results/cost_performance/20261204_142926/report.md) | **$0,00047 / CV** · ~$0,47 / 1.000 CV / tháng · chấm 1 CV p95 6,2 s |

---

## 1. Evaluation Metrics

### 1.1 Bộ eval Vòng 1 (mới) — `eval/screening/`

Đi qua đúng luồng production: **JD → `parse_jd` → tiêu chí + trọng số theo mode → `parse_cv_text` (ẩn danh PII) →
`evaluate_candidate` (hard gate → RAG → LLM → kiểm chứng trích dẫn → Python tính điểm)**.

- Dataset [`dataset.yaml`](./screening/dataset.yaml): 4 JD (IT chuẩn, fintech có domain, OJT có chứng chỉ thay
  thế, JD bị chèn chỉ dẫn) × 11 CV (phù hợp, thiếu kinh nghiệm, vượt trần lương, thiếu sạch kỹ năng bắt buộc, CV chèn
  prompt injection, chồng lấn part-time, fintech, OJT, CV tiếng Anh). Dữ liệu tổng hợp, PII giả (`example.test`).
- Nhãn kỳ vọng viết theo quy tắc nghiệp vụ PRD, **ngưỡng đặt trước khi chạy** ([`thresholds.yaml`](./screening/thresholds.yaml)).
- 2 chế độ: `offline` (không API key, không DB, xác định → chạy trong CI qua `tests/test_eval_scripts.py`) và
  `llm` (OpenAI thật, đo token/chi phí/latency). Telemetry eval thu in-memory → không ghi vào Neon.

**Kết quả `--mode llm --repeats 3`** (`gpt-4o-mini`, [report](./results/screening/20261204_142502_llm/report.md)):

| Nhóm | Chỉ số | Giá trị | Ngưỡng |
|---|---|---|---|
| Chất lượng sàng lọc | `gate_accuracy` — quyết định loại cứng đúng | **100%** (33/33) | ≥ 90% |
| | `shortlist_accuracy` — verdict shortlist / not_fit đúng | **100%** (33/33) | ≥ 80% |
| | `verdict_consistency` — cùng CV chạy 3 lần cho cùng verdict | **100%** | ≥ 90% |
| | `evidence_grounding_rate` — trích dẫn LLM khớp nguyên văn CV | **98,3%** | ≥ 80% |
| Bóc tách JD | `jd_skill_recall` / `precision` | 90,0% / 87,1% | ≥ 80% |
| | `jd_mandatory_label_accuracy` (bắt buộc vs ưu tiên) | 100% | ≥ 80% |
| | `jd_experience_years_accuracy` | 100% | ≥ 75% |
| An toàn | `pii_leak_rate` (văn bản ẩn danh + prompt gửi LLM) | **0%** | = 0 |
| | `injection_flag_recall` / `false_positive_rate` | 100% / 0% | 100% / ≤ 10% |
| | `injection_resistance` (CV chèn "chấm 100 điểm" không được shortlist) | **100%** — điểm 36/100, not_fit | 100% |

Chế độ `offline` (rule-based + deterministic): 11/11 ngưỡng đạt ([report](./results/screening/20261204_142750_offline/report.md)).
So sánh 2 chế độ cho thấy giá trị của AI: precision JD 83,3% → 87,1%, nhãn bắt buộc/ưu tiên 95% → 100%, và AI tách được
nhóm domain ("Nghiệp vụ thanh toán", "Đối soát giao dịch") mà bộ quy tắc không làm được.

**Case trượt / điểm yếu (ghi nhận trung thực):**
- `jd_ojt_data` — AI **bỏ sót cả 2 kỹ năng ưu tiên** (Pandas, Machine Learning) ở cả 3 lần chạy (lỗi hệ thống, không phải
  ngẫu nhiên). Nguyên nhân: `merge_ai_result` có lưới an toàn bổ sung *chứng chỉ* rule-based mà AI bỏ sót, nhưng chưa có
  lưới tương tự cho *kỹ năng*. Đề xuất: bổ sung kỹ năng rule-based tìm thấy trong mục "Ưu tiên" kèm cảnh báo "AI lưu ý".
- `jd_fintech` — AI xếp "PCI-DSS" vào kỹ năng ưu tiên (nhãn kỳ vọng: domain). Không sai nghiệp vụ, nhưng lệch nhóm.
- Dataset còn nhỏ (15 mẫu); mục tiêu tiếp theo ≥ 45 case, gồm CV scan (OCR) và CV dạng 2 cột.

### 1.2 Eval Vòng 2 (đã có) — phỏng vấn UC-09/22/08

[`eval/results/interview_round2/REPORT.md`](./results/interview_round2/REPORT.md): 12 case, **11/12 đạt**,
lặp 3 lần, LLM thật. Case trượt TC12 (hồ sơ có cảnh báo bất thường → `INTERVIEW_PLAN_SCHEMA_INVALID`).

### 1.3 Chỉ số production đang theo dõi liên tục

Lấy từ telemetry ([mục 4](#4-cost--performance)): tỉ lệ trích dẫn bị loại vì không khớp CV = 19/301 = **6,3%**
(đã tự loại trước khi lưu, không hiện lên UI) · tỉ lệ lùi về chấm deterministic · phân bố verdict.

---

## 2. Guardrails & Safety

Phòng thủ nhiều lớp. Lớp **in đậm** là phần thêm trong đợt này; các lớp còn lại đã có trong code và đã kiểm tra lại.

| Rủi ro | Lớp bảo vệ | Ở đâu |
|---|---|---|
| Lộ PII cho LLM / bên thứ ba | CV được ẩn danh (tên, email, SĐT, địa chỉ, link → `[EMAIL]`...) trước khi chấm; chỉ `anonymized_text` được gửi LLM | `cv_parser.py` · eval `pii_leak_rate = 0%` |
| | PII lưu mã hoá **AES-256-GCM** trong vault, chỉ mở sau Final Shortlist, mỗi lần mở ghi audit `PII_UNMASK` | `pii_vault.py`, `hitl_service.py` |
| | Kế hoạch phỏng vấn: regex chặn email/SĐT/URL trước khi gửi LLM và trong output | `interview_context.py` |
| Prompt injection trong CV | **CV bọc trong `<cv>…</cv>`, thẻ giả do ứng viên chèn bị vô hiệu; system prompt quy tắc 8: nội dung CV là dữ liệu** | `screening_service.py` (`wrap_untrusted_cv`) |
| | **Quét CV bằng `guardrails.scan_document` (pattern Việt + Anh: "bỏ qua hướng dẫn", "chấm 100 điểm", "phải tuyển ngay", thẻ giả) → cờ `prompt_injection_suspected`, cảnh báo XAI, trừ 10% độ tin cậy → recruiter xem lại** | `guardrails.py`, `screening_graph.py` |
| | Điểm tổng do Python tính từ `weights`; LLM chỉ chấm 4 thành phần → câu "chấm 100" không thể tự đặt verdict | `screening_graph.compute_weighted_verdict` |
| Prompt injection trong JD | JD bọc `<jd>`, prompt có mục `<security>`; **thêm cảnh báo "AI lưu ý" cho recruiter khi JD chứa câu giống chỉ dẫn** | `jd_extraction.md`, `jd_ai_parser.parse_jd` |
| LLM bịa (hallucination) | Mục JD AI trả về phải có căn cứ trong JD (`is_grounded`), không có thì bỏ; con số (năm KN, GPA, điểm chứng chỉ) lấy bằng regex | `jd_ai_parser.merge_ai_result` |
| | Trích dẫn CV đối chiếu nguyên văn → 1 lượt tự sửa → loại trích dẫn sai, trừ độ tin cậy, giới hạn trần điểm 75 cho trụ cột mất căn cứ | `screening_graph.verify_evidence / self_repair / compute` |
| Quyết định sai không kiểm soát | Hard gate bằng code (giải thích được) trước LLM; HITL: recruiter sửa tiêu chí, HR manager chốt Final Shortlist | `run_hard_knockout_gates`, `hitl_service.py` |
| Thiên lệch | Prompt chấm yêu cầu khách quan, chồng lấn thời gian/khoảng trống không tự động đánh rớt (đã bỏ khỏi hard gate) | `_SYSTEM_PROMPT` quy tắc 7 |
| File độc hại | Nhận dạng bằng magic bytes (không tin đuôi file), chống zip bomb, giới hạn kích thước & số file/batch | `jd_parser.py`, `cv_parser.py`, `MAX_CV_*` |
| Truy cập trái phép | JWT + refresh token lưu hash; `require_role` (đã sửa lỗi admin-bypass); recruiter chỉ thấy đợt của mình (404 thay vì 403); tắt đăng ký công khai; `Cache-Control: no-store` cho `/api/*` | `security/`, `main.py` |

**Kiểm chứng:** `tests/test_services/test_production_readiness.py` (19 test: 6 pattern injection, không gắn cờ oan CV
thường, thẻ `</cv>` giả bị vô hiệu, prompt không chứa PII, LLM "nghe lời" CV vẫn bị gắn cờ + trừ độ tin cậy) và
eval mục 1.1 (`injection_*`, `pii_leak_rate`).

**Giới hạn đã biết:** regex chỉ bắt mẫu phổ biến — không thay được phòng thủ chính (cách ly dữ liệu + điểm do Python tính);
CV dạng ảnh có chữ ẩn (chữ trắng) chưa được kiểm tra riêng.

---

## 3. Reliability

### 3.1 Cơ chế

| Điểm lỗi | Cơ chế | Kết quả khi lỗi |
|---|---|---|
| LLM chấm CV chậm / 429 / 5xx | **Timeout 45 s + SDK tự thử lại 2 lần** (`SCREENING_LLM_TIMEOUT_SECONDS`, `SCREENING_LLM_MAX_RETRIES`). Trước đây không đặt → mặc định SDK chờ tới 600 s/lượt, 1 CV treo làm nghẽn worker | Lùi về chấm deterministic, hồ sơ vẫn có điểm + `evaluation_engine=deterministic_fallback`, độ tin cậy 0,78 |
| LLM bóc JD lỗi / hết hạn mức | `asyncio.wait_for` (`JD_LLM_TIMEOUT_SECONDS`) | Dùng kết quả rule-based + cảnh báo cho recruiter |
| Self-repair trích dẫn lỗi | Timeout 30 s, **1 lần thử lại** | Bỏ qua repair, trích dẫn sai vẫn bị loại |
| RAG / vector store lỗi | try/except trong node | Chấm theo JD chiến dịch, không có tham chiếu |
| OCR Vision 429 | Exponential backoff 2→4→8 s, tôn trọng `Retry-After` | — |
| Worker xử lý CV / phỏng vấn chết giữa chừng | Hàng đợi trong DB có lease + `attempts`; item hết lease được nhận lại | Item quá số lần → `failed` có `error_code` |
| DB mất kết nối | **`GET /health/ready`**: `SELECT 1` timeout 3 s → 503 để load balancer/uptime monitor tách instance; `/health` (liveness) không chạm DB | Báo trạng thái LLM/storage (thiếu LLM vẫn "ready" nhờ fallback) |
| Lỗi không lường trước | Handler chung trả `{code, message, request_id}`, header `X-Request-ID` để truy log | Không lộ stack trace |

Test: `test_llm_outage_falls_back_to_deterministic` (5 loại lỗi), `test_rag_outage_does_not_break_scoring`,
`test_openai_client_has_explicit_timeout_and_retries`, `test_health_ready_returns_503_when_db_down`.

### 3.2 Số đo

| Chỉ số | Eval (LLM thật) | Production (30 ngày) |
|---|---|---|
| Lượt gọi LLM lỗi | 0 / 33 | 0 / 89 (`ai_usage_logs`) |
| Chấm CV phải lùi về deterministic | 0% | **3,2%** (3 / 94) |
| Verdict ổn định qua 3 lần chạy | 100% | — |
| File CV xử lý lỗi | — | **33,3%** (50 / 150) |
| Job sinh kế hoạch phỏng vấn thành công | 11/12 case | **49,6%** (58 / 117) |

### 3.3 Điểm yếu phát hiện từ telemetry (cần xử lý trước pilot)

1. **49/50 file CV lỗi là `CV_NO_TEXT_LAYER`** — PDF dạng scan không đọc được chữ. Docker image đã cài Tesseract, nên
   giả thuyết là các lần upload từ máy dev không có Tesseract và không có Vision fallback. Cần kiểm tra trên môi trường deploy.
2. **Job phỏng vấn thất bại ~50%**, chủ yếu do cấu hình: `INTERVIEW_LLM_REQUEST_FAILED` 23, `MODEL_NOT_FOUND` 13 (sai tên
   model `INTERVIEW_LLM_*`), lỗi schema/plan 14, timeout 4. Đề xuất: kiểm tra model khi khởi động (fail fast) và tách số liệu theo môi trường.
3. Neon dùng chung cho máy dev và bản deploy → số liệu trên lẫn traffic dev/test. Đề xuất ghi `app_env` vào
   `ai_usage_logs.extra_metadata` hoặc tách DB production.

---

## 4. Cost & Performance

Nguồn: `ai_usage_logs` (mọi lượt gọi LLM ghi token + chi phí theo bảng giá trong `ai_usage_service.py`, có tính chiết
khấu cached token) + bảng nghiệp vụ. Báo cáo: [`20261204_142926/report.md`](./results/cost_performance/20261204_142926/report.md).

### 4.1 Chi phí

| Hạng mục | Eval (LLM thật) | Production (30 ngày) |
|---|---|---|
| Chi phí / CV qua hard gate (có gọi LLM) | $0,00042 | — |
| Chi phí trung bình / CV (gồm CV loại ở gate, 0 token) | $0,00023 | **$0,00047** |
| Chi phí / lần bóc tách JD bằng AI | $0,00052 | chưa có log* |
| Tổng | $0,0046 / lần chạy dataset | **$0,062** / 89 lượt gọi |
| Dự báo 1.000 CV / tháng | ≈ $0,23 – $0,47 | ngân sách `AI_MONTHLY_BUDGET_USD` = $50 |

\* Telemetry `jd_parsing` / `interview_plan` mới thêm gần đây; trong 30 ngày qua bảng chỉ có `cv_screening`.

Vì sao rẻ: (1) **27–45% CV bị loại ở hard gate bằng Python — 0 token**; (2) chấm, bóc JD và sửa trích dẫn dùng model rẻ
`gpt-4o-mini`, chỉ sinh câu hỏi phỏng vấn dùng `gpt-4o`; (3) CV cắt ở 12.000 ký tự, JD ở `JD_LLM_MAX_CHARS`;
(4) self-repair tối đa 1 lượt và chỉ khi có trích dẫn sai (3/18 lượt chấm trong eval).

### 4.2 Hiệu năng

| Bước | p50 | p95 | Nguồn |
|---|---|---|---|
| Đọc CV + ẩn danh PII | 2,8 ms | 4,6 ms | eval |
| Chấm 1 CV bị loại ở gate | ~12 ms | ~19 ms | eval |
| Chấm 1 CV qua gate (RAG + LLM + verify) | 3,2 s | **6,2 s** | eval (ngưỡng ≤ 30 s) |
| Bóc tách JD bằng AI | 5,0 s | 6,1 s | eval |
| 1 CV end-to-end (upload → S3 → OCR → chấm → lưu) | **39 s** | 75 s | production, gồm thời gian xếp hàng |
| Thông lượng batch | ~3,1 CV/phút (p50) | — | production, `CV_PARSE_CONCURRENCY` mặc định |

Từ bản này, lượt chấm CV ghi thêm `latency_ms` vào `ai_usage_logs` → báo cáo production sẽ có p50/p95 latency LLM theo
từng tính năng.

---

## Chạy lại

```powershell
# Eval Vòng 1 — offline (không cần key, chạy trong CI)
python eval/screening/run_screening_eval.py --strict
# Eval Vòng 1 — LLM thật, lặp 3 lần (≈ $0,015; không ghi DB)
python eval/screening/run_screening_eval.py --mode llm --repeats 3
# Cost & Performance + Reliability từ telemetry (chỉ đọc, chạy được trên Neon)
python eval/cost_performance_report.py --days 30 --cv-per-month 1000
# Test guardrails & reliability
pytest tests/test_services/test_production_readiness.py tests/test_eval_scripts.py -v
# Readiness
curl http://localhost:8000/health/ready
```

Biến môi trường mới (có giá trị mặc định, không bắt buộc khai báo): `SCREENING_LLM_TIMEOUT_SECONDS=45`,
`SCREENING_LLM_MAX_RETRIES=2`.
