# Spec kit US-19–21 — Vòng phỏng vấn BO-01

**Version:** 4.2 · **Đối chiếu code:** 26/11/2026, nhánh `minhdev` từ `ba4d7d8` và thay đổi planner local · **Trạng thái:** đặc tả hiện trạng triển khai local; chưa nghiệm thu production.

Theo xác nhận của người yêu cầu, US-19/20/21 thuộc phần triển khai này. Bảng phân công cũ có tên khác nhau không phải blocker; chỉ cần cập nhật khi nhóm đồng bộ công việc.

| US | Kết quả phải giao |
| --- | --- |
| US-19 / UC-09 | Mở contact sau Final Shortlist, giải mã từ vault, audit mọi lần đọc/xuất PII. |
| US-20 / UC-22 | Tự sinh kế hoạch và 5–8 câu hỏi có căn cứ sau HR duyệt; chống trùng, retry. |
| US-21 / UC-08 | Xem/sửa plan và câu hỏi, Gross ↔ Net, đối chiếu budget, xuất PDF/Markdown. |

## Nội dung duyệt

- [spec.md](spec.md): hành vi/contract hiện tại theo FR và AC từng US.
- [review.md](review.md): sai khác giữa PRD/thiết kế trước và code hiện tại.
- [plan.md](plan.md): triển khai độc lập và từng patch tích hợp vào luồng cũ.
- [data-model.md](data-model.md): sáu bảng mới tách riêng, giữ nguyên schema bảng cũ và quy trình backfill.
- [contracts.md](contracts.md): API, event, state machine và mã lỗi.
- [tasks.md](tasks.md): công việc theo thứ tự phụ thuộc.
- [verification.md](verification.md): ma trận test và điều kiện nghiệm thu.
- [operations.md](operations.md): cấu hình, migration, worker và rollout dữ liệu cũ.

## Quyết định v4

1. Giữ quyền Final Gate, scoring, ranking và trạng thái HITL hiện có.
2. Tái sử dụng plan/question, auth, campaign policy, PostgreSQL và frontend client/layout.
3. File chức năng mới tách riêng. File thành viên khác chỉ có patch tích hợp nhỏ được liệt kê trong [plan.md](plan.md); không viết lại Flow 5.
4. Ghi job sinh câu hỏi **cùng transaction duyệt**. Worker nhúng hoặc độc lập chỉ xử lý job đã commit; job bền vững trong PostgreSQL.
5. Final Gate chỉ mở eligibility; một audit lúc duyệt không thay cho audit mọi lần xem.
6. Giữ shape response cũ cho shortlist/XAI, thay nguồn PII sang vault và bổ sung audit server.
7. Gross/Net v1: VND/tháng, người lao động cư trú theo hợp đồng; policy phải được xác minh từ nguồn chính thức khi code. Không chốt tỷ lệ theo trí nhớ.
8. Được phép code và kiểm thử. Migration/backfill dữ liệu thật vẫn là operation riêng; test dùng PostgreSQL container riêng, không DB chung.
9. Thêm candidate_pii_vault, resume_private_payloads, interview_plan_state, interview_plan_revisions, interview_generation_jobs, interview_compensation_snapshots. Không thêm cột hay đổi nullable bảng nhóm; active plan/question vẫn materialize vào bảng đã có.

**Hiện trạng:** luồng đã có implementation và test local. Planner mới ưu tiên kỹ năng bắt buộc và khoảng thiếu bằng chứng để tạo câu hỏi kiểm chứng thực hành; HR vẫn quyết định sau phỏng vấn. Phân quyền Recruiter, cơ chế evidence ID, xử lý OpenRouter free 404 và cấu hình worker vẫn khác thiết kế trước. [verification.md](verification.md) ghi bằng chứng test đã chạy và các giới hạn; migration/backfill DB nhóm, LLM thật và nghiệm thu dữ liệu thật chưa hoàn tất.

