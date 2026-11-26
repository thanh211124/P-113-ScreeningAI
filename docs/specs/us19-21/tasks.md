# Tasks v4.1 — US-19–21 theo code hiện tại

Các checkbox dưới đây ghi việc đã có code/test local; chúng không hàm ý đã đạt mọi mục trong PRD hoặc đã rollout DB nhóm. Sai khác đã biết nằm ở [review.md](review.md).

## Đã triển khai

- [x] Rà model/caller và giữ nguyên schema bảng nhóm; quyết định sáu bảng riêng theo yêu cầu.
- [x] Model mới và migration 0c463709dc64 chỉ tạo sáu bảng; đã upgrade trên PostgreSQL test.
- [x] Vault authenticated encryption, entity AAD/key ring, archive raw/metadata và DTO contact.
- [x] Backfill script dry-run/idempotent, candidate/batch/cursor scope; không chạy dữ liệu thật.
- [x] Contact API + đường legacy detail/list/passed/export/mutation; audit actual access/no-store.
- [x] Hook Final Gate cùng transaction, single/bulk/rollback; worker lease/retry/fencing/reconcile.
- [x] Context ẩn danh, citation validator, structured LLM adapter và prompt riêng; không fallback câu chung thành ready.
- [x] Plan state/revision, materialize InterviewPlan/Question cũ, manual edit CAS và regenerate draft/activate.
- [x] Calculator Decimal Gross/Net theo policy có nguồn, caps/rounding/budget unknown.
- [x] Snapshot calculation riêng; preview không INSERT, save tính lại trên server; API xem lịch sử.
- [x] Export PDF/Markdown từ phiên bản đã lưu, contact opt-in/audit, font Noto Sans có license.
- [x] Workspace frontend mới, editor/form validation, reorder/add/remove, tính lương/history và export.
- [x] Route/menu/link từ shortlist; giao diện dùng client/auth/layout sẵn có.
- [x] Config mẫu, dependencies và Compose overlay worker riêng.
- [x] Test API/worker qua PostgreSQL riêng và regression CV/HITL/storage.
- [x] Kiểm tra UI thật bằng hồ sơ demo giả; xem PDF render hai trang, tiếng Việt đầy đủ.

## Cần làm khi tích hợp vào môi trường nhóm

- [ ] Nhóm review diff tại các điểm nối INT-01..08.
- [ ] Chạy migration trên DB nhóm trong quy trình deploy của nhóm; bước này chưa được thực hiện.
- [ ] Tạo/cấu hình key ring thật, rà dry-run dữ liệu hiện có và phối hợp cửa sổ backfill/cutover.
- [ ] Bật INTERVIEW_ENABLED=true, vault mode và worker tại môi trường đích.
- [ ] Smoke LLM thật bằng dữ liệu được phép dùng và đánh giá chất lượng/cá nhân hóa; test tự động hiện dùng generator giả.
- [ ] Nghiệm thu dữ liệu thực và xác nhận owner/tài liệu tiến độ nhóm.

Dữ liệu/DB dùng chung chưa được thay đổi. Các công việc rollout không được tự đánh dấu hoàn tất bằng test local.

