# Vận hành US-19–21

## Chuẩn bị

1. Build/install requirements đã cập nhật; áp dụng Alembic migration mới 0c463709dc64. Migration chỉ tạo sáu bảng riêng, không đổi bảng cũ.
2. Cấu hình biến từ [env mẫu](../../../.env.example). Không commit key thật; key base64 32 byte lấy từ secret store và giữ ổn định qua restart. Key ring giữ key cũ khi rotation.
3. Với dữ liệu hiện có, bắt đầu legacy mode có audit, chạy script dry-run dưới đây, phối hợp cửa sổ cutover trước vault mode. Dữ liệu mới trong vault mode được mã hóa trong transaction upload.
4. Bật `INTERVIEW_ENABLED=true`. Backend mặc định chạy worker nhúng (`INTERVIEW_EMBEDDED_WORKER=true` theo default trong code). Nếu chạy `python -m src.workers.interview_worker` hoặc Compose overlay để có worker riêng, đặt `INTERVIEW_EMBEDDED_WORKER=false` cho backend để chỉ một kiểu worker hoạt động. LLM ưu tiên biến `INTERVIEW_LLM_API_KEY`/`INTERVIEW_LLM_BASE_URL`/`INTERVIEW_LLM_MODEL`, fallback về `OPENAI_API_KEY`/`OPENAI_BASE_URL`/`MODEL_GENERATE`.

Planner hiện gửi CV/JD ẩn danh trong context và để LLM trả citation. Server snap/validate citation; chưa có catalog `evidenceId` hoặc mã `INTERVIEW_SOURCE_INSUFFICIENT`. Nguồn thiếu hoặc output không đạt có thể thành `INTERVIEW_PLAN_INVALID`, `INTERVIEW_PLAN_SCHEMA_INVALID` hay `INTERVIEW_PLAN_GENERATION_FAILED`; worker retry theo giới hạn cấu hình, trừ nhóm lỗi được đánh dấu vĩnh viễn.

Prompt version `bo01-interview-v2` ưu tiên kỹ năng bắt buộc và `priorityGaps`. Câu hỏi AI sinh ưu tiên 15–25 từ, tối đa 35 từ và một ý chính; câu quá dài được yêu cầu viết lại một lượt trước khi lưu. Kế hoạch đã lưu không tự đổi câu hỏi; dùng thao tác “Sinh lại thành bản nháp” rồi HR xem/activate để áp dụng cách hỏi mới.

Với OpenRouter free router, HTTP 404 hiện vẫn thành `INTERVIEW_LLM_MODEL_NOT_FOUND` và failed ngay, giống model cụ thể. Retry thủ công cần được kích hoạt sau khi provider/model hoạt động. Job đã failed không tự reset khi khởi động lại.

## Backfill

Script [backfill_interview_pii.py](../../../scripts/backfill_interview_pii.py) chạy dạng module: python -m scripts.backfill_interview_pii --limit 200. Mặc định chỉ kiểm đếm, không đổi dữ liệu; có --candidate-id để giới hạn. Batch trả nextAfterId để tiếp tục bằng --after-id; không in contact hoặc ciphertext.

Chỉ chạy --apply trên dữ liệu thật sau khi đã duyệt report dry-run, sao lưu và phối hợp reader/writer rollout. --apply yêu cầu vault mode, mã hóa/kiểm tra rồi scrub trong cùng transaction; lỗi rollback. Không chạy trong app startup hoặc Alembic schema migration.

Sau cutover không rollback sang app chỉ đọc plaintext. Original bytes vẫn nằm private object storage, không public bucket.

## Docker

Compose overlay [docker-compose.interviews.yml](../../../docker-compose.interviews.yml) bổ sung biến cho backend và service worker; dùng sau các file Compose môi trường hiện có. Overlay chưa tự đặt `INTERVIEW_EMBEDDED_WORKER=false`, nên backend cũng chạy worker nhúng theo mặc định. Cung cấp key ring trong env file đang dùng, không truyền key thật vào command/history. Backend image đã COPY thư mục src nên bao gồm font Noto Sans và module mới.

## Phạm vi calculator

Ước tính tháng cho resident/standard contract/VND trong năm 2026. Không tự tính case miễn giảm đặc thù, thưởng, khoản miễn thuế hoặc rate BHXH ưu đãi. Policy tách nửa năm theo mức tham chiếu; ngày ngoài hiệu lực bị chặn.
Nguồn và snapshot được trả trong API, xem [compensation_calculator.py](../../../src/services/compensation_calculator.py). Phép tính độc lập điểm CV; preview không ghi DB.

## Bằng chứng kiểm thử

Test dùng PostgreSQL riêng localhost:55439/p113_interview_tests; không dùng DB Neon hiện có. Biến INTERVIEW_TEST_DATABASE_URL kiểm soát integration tests. Chưa chạy backfill hoặc migration trên DB chung/production.
