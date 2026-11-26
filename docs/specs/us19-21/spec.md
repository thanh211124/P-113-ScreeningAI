# Đặc tả hiện trạng US-19–21

Nguồn: [PRD vòng 2](../../prd-v1/06-shortlist-hitl-va-phong-van.md), [ma trận quyền](../../prd-v1/02-vai-tro-va-phan-quyen.md), [review code](review.md).
Wire API dùng camelCase; final_shortlisted là giá trị HITL hiện có, FINAL_SHORTLISTED là tên nghiệp vụ.

Tài liệu này mô tả hành vi của code ở nhánh `minhdev` từ commit `ba4d7d8` và thay đổi planner local ngày 26/11/2026. Các mục dưới đây là hợp đồng hiện tại để đối chiếu triển khai, không phải tuyên bố đã nghiệm thu production. PRD gốc vẫn là nguồn yêu cầu nghiệp vụ; các khác biệt được ghi trong [review.md](review.md).

## 1. Quy tắc chung

- **FR-C01:** API vòng 2 xác thực active user, chỉ cho HR Manager/Admin truy cập. Recruiter bị chặn 403 `CHECKER_ROLE_REQUIRED`, kể cả khi tạo campaign. Screening sai campaign trả 404; chưa final trả 403 `INTERVIEW_NOT_FINAL_SHORTLISTED`; thiếu token dùng lỗi auth 401. GET danh sách chỉ kiểm tra role và campaign tồn tại.
- **FR-C02:** Dùng derive_hitl_status; chỉ final_shortlisted được reveal PII và truy cập vòng 2. Return/reject thu hồi quyền từ request tiếp theo; giữ lịch sử plan, không xóa dữ liệu.
- **FR-C03:** Không thay scoring/ranking/trọng số/OCR/quyền Maker–Checker; không tự gửi email. Vòng 2 không cập nhật điểm CV.
- **FR-C04:** Campaign archived được xem/export nếu đủ điều kiện; cấm sinh/sửa/retry plan và lưu calculation. Kiểm tra backend.

## 2. US-19 / UC-09

### Yêu cầu

- **FR-1901:** Mở contact sau Final Gate qua POST reveal hoặc đường tương thích cũ; trước duyệt không lộ qua detail/list/search/export/tên file/S3 key/file gốc.
- **FR-1902:** PII cấu trúc ở candidate_pii_vault được mã hóa xác thực; key ngoài DB/repo. Không duy trì contact plaintext ở bảng nghiệp vụ sau cutover. Raw CV/metadata được xử lý theo [data-model](data-model.md).
- **FR-1903:** Contact response gồm fullName/email/phone/address/linkedinUrl/githubUrl khi có. DOB/gender chỉ lưu bảo vệ, không trả cho mục đích liên hệ hay đưa vào prompt/export mặc định.
- **FR-1904:** Audit cho từng screening thực sự trả PII: actor, UTC, reason enum, channel, hitlStatus/hitlVersion, tên trường đã trả, requestId; không lưu giá trị PII.
- **FR-1905:** Commit audit trước response; lỗi audit không trả PII. List audit đúng item trong trang có contact, không toàn bộ kết quả trước pagination.
- **FR-1906:** HTTP PII no-store; UI giữ contact trong memory phiên xem, clear khi đổi ứng viên/đóng/logout/quyền mất; không localStorage/query persistence.
- **FR-1907:** Giữ action PII_DE_ANONYMIZED, thêm metadata eventType=PII_UNMASK. Audit lúc Final Gate chỉ là eligibility, không tính là đọc nếu chưa trả dữ liệu.
- **FR-1908:** Không fallback plaintext khi key/vault lỗi; dữ liệu cũ phải qua backfill có kiểm chứng. Không tự xóa cột cũ.

### Nghiệm thu

| Mã | Điều kiện |
| --- | --- |
| AC-19A | Đúng quyền + final → đúng contact và audit đã commit. |
| AC-19B | pending/proposed/rejected/returned → reveal/file gốc bị chặn; response cũ masked đúng contract. |
| AC-19C | Detail includePii=false vẫn trả contact theo contract cũ → vẫn ghi audit. |
| AC-19D | Page trả 3 contact → 3 access audit; masked/ngoài trang không bị tính. |
| AC-19E | Vault/key/audit lỗi → không lộ PII qua response hoặc log. |
| AC-19F | Backfill/scrub kiểm chứng xong; upload mới dùng vault; shortlist/XAI/export cũ hoạt động. |

## 3. US-20 / UC-22

### Yêu cầu

- **FR-2001:** Mọi transition thành final_shortlisted tạo job cùng transaction quyết định; bao phủ single/bulk/legacy; rollback quyết định rollback job.
- **FR-2002:** Job lưu PostgreSQL, worker claim bằng lease/retry; HR không đợi LLM. Backend mặc định chạy worker nhúng khi `INTERVIEW_ENABLED=true` và `INTERVIEW_EMBEDDED_WORKER` không được đặt. Có thêm lệnh worker độc lập và Compose overlay; nếu bật cả hai, hai tiến trình cùng claim job qua DB.
- **FR-2003:** Nguồn: CV ẩn danh, JD `raw_text` cộng tiêu chí JD có cấu trúc (mandatory/preferred skills, requirements, responsibilities, project requirements), mode, verified quotes, kỹ năng thiếu và warnings. Context thêm `mandatorySkills` (tối đa 8) và `priorityGaps` (tối đa 3 kỹ năng bắt buộc còn thiếu bằng chứng). Không gọi HTTP passed-cv để tạo prompt và không giải mã vault cho planner.
- **FR-2004:** CV/JD là dữ liệu, không phải instruction; không tool/email/decision từ nội dung tài liệu. Validate structured output.
- **FR-2005:** Mặc định 45 phút, sửa 15–180 phút; tổng agenda bằng durationMinutes. Mặc định 6 câu, hợp lệ 5–8.
- **FR-2006:** Mỗi câu có category, questionText, rationale, targetSkillOrGap, citation khi có nguồn, rubric poor/acceptable/excellent và orderIndex.
- **FR-2007:** Prompt mặc định 6 câu, yêu cầu ít nhất 4 câu kiểm tra năng lực quyết định của vị trí theo nhiệm vụ/tình huống JD và hồ sơ ứng viên. Validator yêu cầu ít nhất `số câu - 2` thuộc category technical_depth/missing_skill/project_probe. Có `priorityGaps` thì ít nhất một câu `missing_skill` phải nhắm đúng kỹ năng đó và trích JD; có warning thì hỏi làm rõ trung lập. Rubric poor/acceptable/excellent mô tả dấu hiệu quan sát được theo yêu cầu công việc. Một câu kỳ vọng đãi ngộ trung lập, không bịa số tiền. Không tự kết luận tuyển/loại.
- **FR-2008:** Citation CV/JD phải khớp nguồn ẩn danh sau normalize whitespace/case; không bịa pageNumber vì parser chưa có. Không coi flag là kết luận gian lận.
- **FR-2008a:** Prompt hiện gửi chuỗi CV/JD ẩn danh trong JSON và yêu cầu model trả `contextCitation` cùng `citationSource`; chưa có catalog đoạn bằng chứng hoặc `evidenceId`. Server thử snap citation về nguồn rồi kiểm tra chuỗi sau normalize. Lượt self-repair có thể gửi lại câu trả lời và yêu cầu sửa citation.
- **FR-2008b:** JD gồm `raw_text` nếu đủ dài và phần cấu trúc title, department, education, experience, mandatory/preferred skills, requirements, responsibilities, project requirements. Chưa kiểm tra thiếu nguồn CV/JD bằng mã lỗi nguồn riêng trước khi gọi LLM. Missing skill là focus point; với `priorityGaps`, validator yêu cầu ít nhất một câu `missing_skill` có `targetSkillOrGap` khớp và citation từ JD.
- **FR-2009:** Không giữ lock khi gọi LLM; claim/publish transaction ngắn. Trước publish kiểm tra lại HITL, approvalVersion và input hash.
- **FR-2010:** Thiếu key/timeout/output sai → retry hoặc failed rõ, không fallback câu chung rồi báo ready. Retry tự động tối đa 3 lần, backoff; retry thủ công sau khắc phục.
- **FR-2010a:** Mọi HTTP 404 từ LLM hiện thành `INTERVIEW_LLM_MODEL_NOT_FOUND` và job failed ngay, kể cả `openrouter/free`. Model chọn `INTERVIEW_LLM_MODEL` nếu có, nếu không dùng `MODEL_GENERATE`. UI hiện chỉ hướng kiểm tra `MODEL_GENERATE` khi nhận mã lỗi này.
- **FR-2011:** Sinh lại tạo draft mới, không ghi đè active đã chỉnh. Activate bằng expectedVersion và xác nhận; giữ revision cũ. Return/reject ngăn pending/running publish.

### Nghiệm thu

| Mã | Điều kiện |
| --- | --- |
| AC-20A | Final Gate commit → pending job → worker → ready plan 5–8 câu, không cần nút thủ công. |
| AC-20B | Bulk mixed/rollback → job chỉ tồn tại cho quyết định thành công đã commit. |
| AC-20C | Trùng event/2 worker/restart → một generation publish một lần. |
| AC-20D | Đang sinh mà HR return/reject → không publish; duyệt lại dùng approvalVersion mới. |
| AC-20E | Câu trùng/PII/citation không khớp CV/JD ẩn danh bị từ chối; code hiện chưa dùng evidence ID. |
| AC-20F | Agenda/rubric/cá nhân hóa đạt; mode OJT tập trung dự án phù hợp. |

## 4. US-21 / UC-08

### UI và biên tập

- **FR-2101:** “Chuẩn bị phỏng vấn” trên Shortlist đã chốt mở page mới trong auth/layout cũ. Chọn campaign/ứng viên; UI hiện có hai tab `Kế hoạch & Câu hỏi` và `Đãi ngộ Gross/Net`, cùng trạng thái empty/loading/pending/running/failed/ready/retry.
- **FR-2102:** Sửa agenda, notes, câu hỏi/rubric, reorder/add/remove 5–8; save atomic với expectedVersion tăng monotonic trong bảng state riêng. Conflict 409 giữ draft UI và cho tải bản mới.
- **FR-2103:** Contact mở riêng có audit, không gộp plan/prompt. Điểm vòng 1 read-only. Khi mất quyền, clear contact, dừng thao tác; không hứa thu hồi bản đã tải.
- **FR-2104:** Xem draft sinh lại trước activate, bản cũ giữ revision; không tự thay nội dung đã sửa.

### Gross/Net

- **FR-2105:** V1 hỗ trợ VND/tháng, người lao động cư trú theo hợp đồng; không suy diễn thưởng/thu nhập ngoài hợp đồng. Ngoài scope trả UNSUPPORTED_COMPENSATION_CASE.
- **FR-2106:** Input calculationDate/policyId/direction/amount/insuranceSalary/region nếu cần/dependents/giảm trừ hợp lệ. Tỷ lệ, bậc, caps và ngày hiệu lực lấy policy server đã xác minh từ nguồn chính thức khi code, không nhận tỷ lệ tùy ý từ client.
- **FR-2107:** Decimal; trace phần đóng người lao động, thu nhập chịu thuế, giảm trừ, thu nhập tính thuế, thuế từng bậc, net. Employer cost riêng, không trừ employer contribution vào net.
- **FR-2108:** Net → Gross dùng cùng policy, bounded search, residual tối đa 1 VND theo rounding policy; không hội tụ trả lỗi.
- **FR-2109:** Budget JD thiếu là unknown, không mặc định 0. So sánh gross với gross budget; không so chéo currency, employer cost chỉ báo riêng.
- **FR-2110:** Preview không ghi DB; “Lưu bản tính” ghi interview_compensation_snapshots với input/policy/output/trace để export tái hiện. Giữ nguyên CompensationReconciliation và nullable của bảng nhóm; ngân sách thiếu được biểu diễn unknown trong snapshot, không điền 0 giả và không thay screening/JD.

### Xuất phiếu

- **FR-2111:** PDF/Markdown từ revision đã lưu: maskedCode, JD, agenda, câu hỏi/rubric và phần ghi chép. Có thể chọn contact và calculation đã lưu.
- **FR-2112:** Mặc định không contact/lương; includePii=true phải có reason và audit. Server đọc vault; calculationId phải đúng screening; không dùng PII/tiền client gửi làm nội dung tin cậy.
- **FR-2113:** PDF dùng font tiếng Việt, Markdown escape nội dung; filename hiện là `interview_{maskedCode}_v{activeVersion}.{format}` theo edit version, không dùng revision number.
- **FR-2114:** MIME/disposition đúng, no-store, audit INTERVIEW_EXPORTED; thêm PII_UNMASK khi có contact; không public link.
- **FR-2115:** Trong header workspace của từng ứng viên, nút `Xuất PDF câu hỏi` nằm cạnh nút sinh lại bản nháp. Nút chỉ hoạt động khi có active plan hợp lệ; PDF riêng ghi tên thật của ứng viên ở đầu và dùng tên đó làm tên file, cùng vị trí, phiên bản, câu hỏi, trọng tâm, căn cứ, rubric và dòng ghi chép. Server chỉ mở trường họ tên từ vault và ghi audit PII; không kèm email, số điện thoại, agenda, notes chung hoặc bản tính đãi ngộ. Bản nháp sinh lại chưa activate không được xuất qua nút này.

### Nghiệm thu

| Mã | Điều kiện |
| --- | --- |
| AC-21A | Mở đúng ứng viên từ shortlist, edit/save hoạt động; 2 người cùng version chỉ một save thành công. |
| AC-21B | Golden cases theo policy đã xác minh, biên bậc/cap/dependents/missing budget/currency sai. |
| AC-21C | Preview không ghi DB; saved calculation không đổi khi policy mới xuất hiện. |
| AC-21D | PDF/MD đúng revision, tiếng Việt và tùy chọn contact/calculation; audit đúng. |
| AC-21E | Direct API ngoài quyền/chưa final/archived mutation bị chặn. |
| AC-21F | Auth/campaign/shortlist/XAI/override/Final Gate/CSV-XLSX không hồi quy ngoài thay đổi PII đã xác định. |

