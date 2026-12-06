# Cost & Performance — telemetry production

> Tạo lúc 2026-12-04 14:29 +0700 · cửa sổ **30 ngày** · môi trường `development` · nguồn: bảng `ai_usage_logs`, `screenings`, `cv_extraction_*`, `interview_generation_jobs` (truy vấn read-only, `eval/cost_performance_report.py`).

## Tóm tắt

| Chỉ số | Giá trị |
|---|---|
| Tổng chi phí AI | **$0.0617** / 89 lượt gọi |
| Chi phí trung bình / CV (gồm CV loại ở gate) | $0.00047 |
| Chi phí / lần bóc tách JD bằng AI | $— |
| Chi phí / lần sinh kế hoạch phỏng vấn | $— |
| Ước tính / tháng ở 1,000 CV | $0.47 (ngân sách `AI_MONTHLY_BUDGET_USD` = $50) |
| CV đã chấm | 132 — loại ở gate (0 token): 27.3% |
| Tỉ lệ lỗi lượt gọi LLM | 0.0% |
| Tỉ lệ chấm phải lùi về deterministic | 3.2% |
| CV xử lý lỗi / phải thử lại | 33.3% / 1.3% (trên 150 file) |
| Job sinh kế hoạch phỏng vấn thành công | 49.6% |
| Thời gian 1 CV end-to-end (upload → có điểm) | p50 39.0 s · p95 75.3 s |

## Chi phí & latency theo tính năng

| Feature | Model | Lượt | Lỗi | Prompt tok | Cached tok | Output tok | USD | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|---|
| cv_screening | gpt-4o-mini | 89 | 0 | 279,258 | 0 | 33,066 | 0.06172 | — | — |

Latency trống (—) = điểm gọi đó chưa ghi `latency_ms` (CV scoring ghi từ bản này trở đi).

## Engine chấm CV

| engine | n |
|---|---|
| hybrid_llm | 91 |
| stage1_short_circuit | 36 |
| deterministic_fallback | 3 |
| unknown | 2 |

## Phân bố verdict

| verdict | n |
|---|---|
| not_fit | 60 |
| potential_match | 37 |
| strong_match | 33 |
| uncertain | 2 |

## Trạng thái xử lý file CV

| status | n | retried | p50_s | p95_s |
|---|---|---|---|---|
| processed | 94 | 0 | 39.01 | 75.28 |
| failed | 50 | 2 | 14.18 | 120.33 |
| duplicate | 6 | 0 | 0.00 | 0.00 |

## Lỗi xử lý CV (top 10)

| error_code | n |
|---|---|
| CV_NO_TEXT_LAYER | 49 |
| CV_PROCESSING_ERROR | 1 |

## Batch upload

| batches | files | p50_files | max_files | p50_cv_per_min |
|---|---|---|---|---|
| 44 | 126 | 1.00 | 9 | 3.14 |

## Job sinh kế hoạch phỏng vấn

| state | n | retried |
|---|---|---|
| failed | 59 | 48 |
| succeeded | 58 | 23 |

## Lỗi sinh kế hoạch phỏng vấn (top 10)

| error_code | n |
|---|---|
| INTERVIEW_LLM_REQUEST_FAILED | 23 |
| INTERVIEW_LLM_MODEL_NOT_FOUND | 13 |
| INTERVIEW_PLAN_INVALID | 9 |
| INTERVIEW_PLAN_SCHEMA_INVALID | 5 |
| INTERVIEW_LLM_TIMEOUT | 4 |
| INTERVIEW_WORKER_LEASE_EXHAUSTED | 3 |
| INTERVIEW_LLM_OUTPUT_TRUNCATED | 1 |
| INTERVIEW_SOURCE_INSUFFICIENT | 1 |

## Chất lượng trích dẫn (CV chấm bằng LLM)

| n | verified | pruned | avg_pruned | injection_flagged |
|---|---|---|---|---|
| 91 | 282 | 19 | 0.37 | 0 |

## JD

| n | ai_parsed |
|---|---|
| 35 | 18 |

## Chi phí theo ngày

| day | calls | cost_usd |
|---|---|---|
| 2026-11-19 | 5 | 0.00256 |
| 2026-11-20 | 2 | 0.00095 |
| 2026-11-21 | 5 | 0.00258 |
| 2026-11-22 | 17 | 0.00937 |
| 2026-11-25 | 5 | 0.00305 |
| 2026-11-26 | 8 | 0.00679 |
| 2026-11-27 | 30 | 0.02333 |
| 2026-11-28 | 14 | 0.01091 |
| 2026-11-29 | 1 | 0.00097 |
| 2026-12-02 | 2 | 0.00121 |

