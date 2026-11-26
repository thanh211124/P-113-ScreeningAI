# Review v4 — quyết định và hiện trạng triển khai

## Đối chiếu code 26/11/2026 (`minhdev`, từ `ba4d7d8`)

Những mục sau ghi **hành vi hiện có**, không tự nhận là đã đạt PRD gốc:

| Phạm vi | Code hiện tại | Sai khác với thiết kế trước |
| --- | --- | --- |
| Quyền vòng 2 | `interview_repository.check_access`, API danh sách và page chỉ nhận HR Manager/Admin; Recruiter nhận 403. Screening chưa final nhận 403. | FR-C01 cũ cho Recruiter xem campaign mình tạo và yêu cầu 404 khi ngoài quyền/chưa final. |
| Nguồn planner | Context chứa chuỗi `cv`/`jd`; JD gồm raw text và criteria. Thêm `mandatorySkills`/`priorityGaps` để prompt ưu tiên câu hỏi thực hành; validator yêu cầu phần lớn câu thuộc nhóm kiểm tra năng lực và câu `missing_skill` nhắm đúng gap, trích JD. LLM tự trả citation, server snap và validate. | Chưa có catalog `evidenceId`, chưa gắn citation bằng ID trên server hoặc có lỗi thiếu nguồn riêng. Chưa đo được chất lượng phân biệt năng lực thực tế; cần eval với CV/JD mẫu. |
| LLM 404 | Bất kể model, HTTP 404 thành `INTERVIEW_LLM_MODEL_NOT_FOUND`, failed ngay. | Chưa phân biệt `openrouter/free` hết endpoint để retry. UI chỉ nhắc `MODEL_GENERATE`. |
| Worker | `INTERVIEW_EMBEDDED_WORKER` mặc định true. Compose overlay còn chạy worker service riêng. | Khi dùng overlay mà không tắt worker nhúng, cả hai cùng poll/claim DB. |
| UI/export | Hai tab `Kế hoạch & Câu hỏi`/`Đãi ngộ Gross/Net`; filename export theo `activeVersion`. | Thiết kế cũ ghi ba tab và filename theo revision. |

Xem [spec.md](spec.md), [contracts.md](contracts.md) và [operations.md](operations.md) cho contract hiện tại. PRD và tài liệu phân quyền nhóm chưa được thay đổi trong lần đối chiếu này.

## Quyết định hiện tại

Người yêu cầu xác nhận nhóm thống nhất **thêm bảng riêng** và cho phép code US-19/20/21. Phương án v3 thêm cột vào bảng cũ bị thay thế. Sáu bảng mới được mô tả tại [data-model.md](data-model.md); bảng cũ không đổi schema.

## Bằng chứng từ code trước khi nối

- HITL có derive_hitl_status/get_hitl_version và Final Gate dùng caller transaction; đây là điểm ghi outbox bao phủ single/bulk/legacy.
- Detail có thể trả PII sau final dù includePii=false; list blindMode=false thiếu access audit. Các đường này được nối vào provider/audit dùng chung.
- passed-cv, CSV/XLSX và original-file đã có guard/audit; giữ contract cũ, đổi nguồn contact/storage mapping sang vault trong vault mode.
- Candidate.full_name/email NOT NULL nên rollout dùng marker/null tương thích, không drop/đổi cột.
- InterviewPlan/Question đã có nội dung nhưng thiếu revision/job/state; active plan vẫn materialize vào bảng cũ, phần quản lý mới tách bảng.
- CompensationReconciliation không biểu diễn unknown budget do NOT NULL; snapshot mới giữ dữ liệu chính xác mà không sửa model của thành viên khác.

## Điểm đã được sửa khi kiểm thử

- Enqueue sau commit được thay bằng INSERT job cùng transaction; worker không chạy trong request HR.
- Metadata eventType phân biệt đủ điều kiện xem với access PII thật, giữ action legacy để không phá test/report cũ.
- Audit detail không còn phụ thuộc includePii=true; list audit đúng trang trả contact.
- Sinh lại là draft có revision và CAS edit_version; lỗi hiển thị draft cũ sau manual edit đã có regression test.
- Contact không gán ngược vào ORM; metadata private/file key giải mã bằng archive service khi cấp URL có quyền.
- Snapshot lương đã lưu có API lịch sử để mở lại; preview không được đưa vào export như một bản đã lưu.
- Deep link vòng phỏng vấn giữ đúng screening ID ngay cả khi không nằm trong trang danh sách đầu; có phân trang cho batch lớn.

## Môi trường và giới hạn

Python 3.12 của .venv vẫn tồn tại; lỗi lần rà soát đầu do sandbox chặn interpreter. Baseline HITL trước code: 15 pass.
Kiểm thử mới dùng PostgreSQL container riêng; không migrate/backfill DB nhóm. LLM test sử dụng adapter giả với dữ liệu tổng hợp; chưa đo chất lượng câu hỏi trên CV thực hoặc gọi LLM production.
Policy đã đối chiếu nguồn chính thức cho phạm vi tính lương tháng resident tiêu chuẩn năm 2026; không hỗ trợ miễn giảm đặc thù hoặc năm khác.

