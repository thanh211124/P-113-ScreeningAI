# Mô hình dữ liệu v4 — bảng riêng theo thống nhất nhóm

**Trạng thái:** Đã được người yêu cầu cho phép triển khai. Quyết định v4 thay thế phương án thêm cột ở v3. Không sửa schema các bảng có sẵn.

## Bảng cũ tái sử dụng

- [Screening](../../../src/models/screening.py): eligibility, JD/CV, score và HITL version.
- [InterviewPlan/InterviewQuestion](../../../src/models/interview.py): materialize active plan/câu hỏi để tương thích model đã có.
- [AuditLog](../../../src/models/hitl.py): access PII, edit/activate/export; không tạo bảng audit khác.
- [Candidate/Resume](../../../src/models/candidate.py): identity mã hóa chuyển qua bảng riêng; giữ cột cũ với marker/null sau cutover có kiểm chứng.
- [CompensationReconciliation](../../../src/models/reconciliation.py): không sửa nullable và không ép ngân sách thiếu thành số 0; snapshot vòng 2 lưu riêng.

## Sáu bảng mới thuộc US-19–21

Định nghĩa tại [interview_workflow.py](../../../src/models/interview_workflow.py).

| Bảng | Lý do tách khỏi bảng nhóm |
| --- | --- |
| candidate_pii_vault | Contact mã hóa xác thực theo PRD; PK candidate_id. |
| resume_private_payloads | Raw OCR/tên file/mapping chứng từ nhạy cảm được mã hóa; PK resume_id. |
| interview_plan_state | Một state/screening; active plan/revision, edit_version monotonic, bộ đếm revision. |
| interview_plan_revisions | Snapshot plan/agenda/questions bất biến; unique screening_id + revision_number; source AI/manual, approval_version/input_hash. |
| interview_generation_jobs | Transactional outbox, lease/fencing/retry/idempotency; không sử dụng notes hoặc audit làm queue. |
| interview_compensation_snapshots | Input/policy/output/trace đã lưu, không PII; hỗ trợ ngân sách chưa biết mà không đổi reconciliation của nhóm. |

## Vận hành

- Final Gate ghi decision + job cùng transaction. Worker chỉ thấy job đã commit.
- Worker claim SKIP LOCKED, lease 180 giây; LLM timeout 90 giây, không giữ DB lock qua network. Publish lock screening trước rồi state; kiểm tra lease, approval/version và nguồn.
- Regenerate tạo draft revision, không tự thay active. Edit/activate CAS theo state.edit_version, không có lỗi ABA khi đổi plan ID.
- Tối đa 3 attempts; retry 30/120 giây; restart và scan bù không tạo trùng.
- Snapshot lương không đổi khi policy mới được publish. Preview không INSERT.

## Rollout PII

- INTERVIEW_ENABLED mặc định false để app cũ khởi động trước migration; bật true cùng worker sau migration.
- INTERVIEW_PII_MODE=legacy hỗ trợ dữ liệu cũ có audit; mode vault mới đạt yêu cầu lưu mã hóa của US-19. Không coi legacy mode là nghiệm thu vault.
- Vault mode yêu cầu key ring hợp lệ, missing/decrypt/audit lỗi không fallback plaintext.
- Writer lưu ciphertext cùng transaction rồi thay contact bằng marker/null, raw vào encrypted archive. Readers dùng contact map/DTO, không ghi plaintext trở lại ORM.
- Backfill dry-run/idempotent + decrypt-verify trước scrub. Không chạy dữ liệu thật tự động hoặc migration sửa dữ liệu cá nhân.
- Migration schema mới sau head thực tế, không sửa migration cũ. Sau scrub chỉ rollback về app tương thích vault.

## Contracts

[contracts.md](contracts.md) dùng revisionId/draftRevisionId; calculationId là InterviewCompensationSnapshot.id. Không còn sáu cột plan hoặc nullable budget của phương án v3.

