# Kế hoạch v4 — thêm bảng riêng, nối vào luồng đã có

Đã được người yêu cầu cho phép code theo thống nhất nhóm. [data-model.md](data-model.md) là nguồn thiết kế schema hiện tại.

## Luồng

HR duyệt đơn/bulk/legacy → transaction quyết định + generation job → worker → revision → active InterviewPlan/Questions → workspace → edit/reveal → calculate/save → MD/PDF.

## Phạm vi file

- File mới: model workflow sáu bảng, schemas/API interviews, config riêng, services vault/context/planner/jobs/compensation/export, worker, migration, scripts, test và frontend feature/page/API.
- Bảng có sẵn giữ schema; không bổ sung cột InterviewPlan/Resume/CompensationReconciliation.
- Điểm nối chung chỉ: writer CV, legacy contact readers/serializers, Final Gate enqueue/invalidate, app router/model registration, frontend route/nav/link và dependencies/runtime.
- Không đổi scoring, pairing, OCR, Maker–Checker, trọng số hoặc thuật toán shortlist.
- Không ghi đè thay đổi Docker/docs đang có của thành viên khác; runtime riêng bằng Compose override mới khi cần.

## Các patch tích hợp

| ID | Nơi | Patch |
| --- | --- | --- |
| INT-01 | upload_resumes_batch | Trong vault mode lưu contact/raw archive bằng adapter rồi marker dữ liệu public; pairing/scoring hoàn tất trước bước này. |
| INT-02 | apply_final_gate_decision | Khi enabled ghi job cùng transaction; invalidate pending khi return/reject. Không network. |
| INT-03 | screenings + export serializers | DTO/contact map từ vault cho response có PII; audit đúng list page/detail/passed/export/mutation/file; giữ response shape. |
| INT-04 | Audit helper | Eligibility event khác access thật; giữ action cũ và thêm metadata eventType. |
| INT-05 | main/models init | Import sáu model và include router/error handler; không đổi schema model cũ. |
| INT-06 | frontend routes/nav | Page vòng 2 trong auth/layout hiện tại. |
| INT-07 | shortlist | Link chuẩn bị phỏng vấn + clear contact context; không viết lại UI Flow 5. |
| INT-08 | dependencies/override | Crypto/PDF package, worker nhúng mặc định và service riêng tùy chọn; khi dùng service riêng cần tắt worker nhúng. Config mẫu không có secrets thật. |

## Kiểm chứng

Đã xác minh baseline HITL: 15 test pass bằng Python 3.12 ngoài sandbox. Lỗi interpreter trước đó do sandbox, không phải Python đã bị gỡ. Test mới dùng PostgreSQL container riêng, không dùng Neon/DB chung và không thực thi backfill thật.

Dùng skill Python fact-grounded và PDF. Các policy thuế/bảo hiểm phải có nguồn chính thức, ngày hiệu lực và golden cases; phạm vi VND/tháng, resident, hợp đồng tiêu chuẩn. [verification.md](verification.md) là gate bàn giao.

