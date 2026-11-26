# Verification và Definition of Done

## Phạm vi đối chiếu 26/11/2026

Kết quả test dưới đây được ghi từ lần chạy 22/11, chưa phải lần chạy lại sau khi đối chiếu tài liệu. Code hiện không dùng `evidenceId`, chưa phân biệt OpenRouter free HTTP 404, chặn Recruiter ở vòng 2 và có thể chạy cả worker nhúng lẫn worker riêng. Những case tương ứng trong ma trận bên dưới là **mục tiêu thiết kế trước**, chưa được xác nhận đạt bằng implementation hiện tại. Xem [review.md](review.md).

Ngày 26/11: sau thay đổi planner v2, `tests/test_services/test_interview_core.py` chạy 17 pass; Ruff cho file code/test vừa sửa đạt. Test mới kiểm tra `mandatorySkills`/`priorityGaps`, nguồn JD kết hợp, số câu hỏi trọng tâm và câu kiểm chứng gap phải nhắm đúng kỹ năng, trích JD. Chưa đo chất lượng phân biệt ứng viên bằng LLM thật hoặc bộ CV/JD đại diện.

Chức năng PDF câu hỏi: test tập trung mới nhất chạy 21 pass, 6 API test skip vì chưa cấu hình PostgreSQL test riêng. Test kiểm tra nội dung câu hỏi với tên thật, filename UTF-8 và từ chối contact/calculation tùy chọn trong chế độ này; API test vault/audit đã viết nhưng bị skip cùng nhóm API. Ruff backend, lint file frontend được sửa và `npm run build` đạt. PDF mẫu một trang đã render/xem: tên và tiếng Việt rõ, không cắt chữ. Nút nằm cạnh nút sinh bản nháp; bản đã lưu mới được xuất, trạng thái nguồn đổi/chưa có plan bị chặn. `npm run lint` toàn frontend còn 3 lỗi có sẵn tại export helper trong `xai-analysis-pane.tsx`, ngoài phạm vi thay đổi PDF.

## Kết quả đã chạy — 22/11/2026

- Focused pytest: **48 passed** (core interview, API/worker PostgreSQL, HITL Flow 5, CV screening, storage); một cảnh báo fitz deprecated từ luồng cũ.
- Suite rộng gồm auth/campaign/JD: **110 passed, 1 failed**. Lỗi `test_full_auth_lifecycle`: assert token refresh khác token login khi cả hai tạo trong cùng giây. Hàm JWT hiện tại dùng iat/exp độ chính xác giây, không có jti; module auth/JWT không bị sửa trong đợt này. Chưa tuyên bố toàn bộ regression xanh.
- Ruff cho module mới và các file tích hợp: đạt. Frontend `npm run lint` và `npm run build`: đạt; build còn cảnh báo bundle lớn.
- PostgreSQL test riêng: migration tạo sáu bảng chạy được; kiểm thử API/worker sử dụng generator giả có kiểm tra grounding, chưa xác nhận chất lượng LLM thật.
- Browser với hồ sơ giả: xem/mở PII, sửa/lưu plan, tính/lưu lương; đã xem light/dark. PDF tiếng Việt render hai trang đã kiểm tra bằng hình ảnh.
- Chưa chạy migration/backfill trên DB nhóm, chưa smoke LLM thật hoặc nghiệm thu CV thật.

Ma trận dưới đây là mục tiêu nghiệm thu, không có nghĩa tất cả biến thể trong từng hàng đã được tự động hóa.

## 1. Kế hoạch test theo AC

| Suite mới / phạm vi | Case bắt buộc | Bao phủ |
| --- | --- | --- |
| Vault unit | Encrypt/decrypt, random nonce, AAD sai, ciphertext sửa, key missing/rotation, không log payload | FR-1902/1908 |
| PII API integration | Role/campaign/screening boundary; mỗi trạng thái HITL; audit commit lỗi; no-store | AC-19A/B/E |
| Legacy PII integration | Detail includePii=false, list pagination/blind, passed-cv, mutation detail, CSV/XLSX, original-file | AC-19C/D/F |
| Backfill fixture | Dry-run không đổi dữ liệu, chạy lại, verify trước scrub, marker NOT NULL, raw/filename/archive, rollback app-compatible | AC-19F |
| Context/planner unit | Hiện có kiểm tra mode OJT/Experienced, missing skill/flag/strength, citation khớp CV/JD, câu trùng, injection/PII và output thiếu. Evidence ID giả, citation gắn từ catalog và lỗi nguồn CV/JD rỗng là case thiết kế cũ chưa có trong code. | AC-20E/F (một phần) |
| Job DB integration | Final transaction rollback, bulk mixed, idempotency, SKIP LOCKED 2 worker, lease expiry/fencing, restart, retry exhausted | AC-20A/B/C |
| Workflow DB integration | Return/reject hoặc archived khi running; source hash đổi; reapprove mới; regenerate draft và activate conflict | AC-20D, AC-21A/E |
| Calculator unit | Policy verified golden cases, zero/negative/overflow, dependents, mỗi bracket/cap ±1 VND, rounding, Net→Gross residual, unsupported date/currency | AC-21B |
| Compensation API integration | Preview không INSERT; saved snapshot tính server; calculationId cross-screening; missing JD budget | AC-21C/E |
| Export integration + visual | MD/PDF đúng active version, contact opt-in/audit, UTF-8/font nhúng, nhiều trang, long text, no remote assets, headers | AC-21D |
| UI/integration | Deep link, empty/poll/error/retry, editor 5–8/reorder, conflict giữ draft, lose permission, contact clear, saved calculation/export | AC-21A/D/E |
| Regression existing | Auth/campaign/upload/pairing/dedup/score/shortlist/override/Final Gate/XAI/CSV-XLSX | AC-21F |

V4 kiểm thử sáu bảng riêng: vault/archive, state/revisions/jobs và compensation snapshots; active question materialize vào bảng nhóm. Schema các bảng cũ không đổi; generation_key unique, revision number unique và state PK bảo đảm chống trùng.

Test concurrency phải dùng PostgreSQL thực trong DB test riêng, không chỉ mock AsyncSession. Mock LLM cho test deterministic; smoke LLM thật tùy môi trường, không dùng CV thật hoặc tự gửi dữ liệu sản xuất.

## 2. Kịch bản E2E chính

1. Recruiter tạo/upload qua luồng cũ, hồ sơ pending: plan/reveal/file/export vòng 2 bị chặn.
2. Recruiter propose; HR khác người chốt final ở API hiện tại: decision và job commit cùng transaction.
3. HR nhận response ngay, không chờ LLM; worker tạo plan ready; agenda 45 phút/6 câu có nguồn.
4. Shortlist cũ vẫn hiện theo blind toggle; contact thật đến từ vault, từng response có access audit phù hợp.
5. Bấm “Chuẩn bị phỏng vấn”; xem/sửa; hai phiên cùng version gây conflict có kiểm soát.
6. Gross→Net rồi Net→Gross; preview không ghi; save lưu policy/output snapshot.
7. Export MD/PDF mặc định không PII/lương; export chọn contact/calculation có đúng dữ liệu và audit.
8. HR return khi đang generate: không publish; request vòng 2 bị chặn, UI clear contact. Reapprove dùng version mới, không mất revision cũ.
9. Lặp với bulk mixed và process worker restart để chứng minh outbox/retry.

## 3. Kiểm tra kỹ thuật

- Python: .venv Python 3.12 chạy được ngoài sandbox; lỗi ban đầu do quyền sandbox. Dùng interpreter đã cấu hình; không cần tạo đè môi trường nhóm.
- Chạy ruff cho file mới/patch và focused pytest theo suites trên; sau patch chung chạy test liên quan Flow 3/5/API auth/campaign đang có.
- Theo [AGENTS frontend](../../../P-113-frontend/AGENTS.md): npm run lint và npm run build. Nếu chưa có UI test runner, thêm kiểm chứng browser cho luồng critical thay vì giả định build là E2E.
- Khi triển khai PDF thực tế: dùng skill PDF, render trang, xem tiếng Việt/ngắt trang/bảng; parser text-only chưa đủ nghiệm thu layout.
- Migration/schema trên DB test: upgrade từ head, backfill fixture, verify, downgrade schema chỉ trên fixture và theo dependency; không drop vault DB thật.
- Worker trong runtime image khởi động đủ dependencies; smoke API/worker cùng DB, key config và fail behavior rõ.

## 4. Điều kiện done từng US

- **US-19:** AC-19A..F có evidence; contact từ vault, raw private data được bảo vệ; audit đầy đủ legacy + API mới; không còn reader plaintext bypass trong rollout.
- **US-20:** AC-20A..F có evidence; trigger tự động qua HR gate thực, worker bền vững, 5–8 câu/agenda/rubric có căn cứ, retry/concurrency/thu hồi đúng.
- **US-21:** AC-21A..F có evidence; UI editing, calculator verified policy và saved snapshot, MD/PDF đã xem, regression cũ đạt.
- Code độc lập chạy được nhưng chưa nối INT không tính hoàn thành. Policy pháp lý chưa verified không tính calculator done. Demo mock không thay cho E2E DB/API thật.

