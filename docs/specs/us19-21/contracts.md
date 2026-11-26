# Contracts API, event và tương thích

## 1. Quy ước

Prefix chuẩn **/api**, mount thêm **/api/v1** như router hiện tại. JSON camelCase qua alias Pydantic; ID UUID string; timestamp UTC ISO-8601; số tiền JSON string để không mất Decimal. HITL lower-case như code cũ.

Base cá nhân: **B = /campaigns/{campaignId}/screenings/{screeningId}**. Namespace riêng không đè route screenings hiện tại. Dùng Bearer JWT và get_current_user. Code hiện chỉ cho HR Manager/Admin truy cập vòng 2; endpoint theo screening kiểm tra screening.job_id và Final Shortlist. Recruiter bị từ chối 403.

Error mới theo shape endpoint campaign đã kiểm tra: `{"code":"...","message":"..."}`; dùng adapter normalizeError frontend hiện có. Không log body contact/prompt/ciphertext.

## 2. Danh sách endpoint mới

| Method / đường sau prefix | Request chính | Response |
| --- | --- | --- |
| GET /campaigns/{campaignId}/interviews | page=1,size=20 (max 100) | 200 danh sách final_shortlisted không contact; maskedCode, screeningId, rank, activeVersion. Không có `planState`. |
| POST B/pii/reveal | reason enum | 200 contact + auditId; no-store. |
| GET B/interview/plan | Không | 200 envelope state + activePlan/draft/job; missing vẫn 200 với state=not_generated. |
| POST B/interview/generations | mode=initial/retry/regenerate, expectedVersion, requestKey UUID | 202 pending/running job; 200 nếu replay đã có kết quả; Idempotency theo actor/screening/requestKey. |
| POST B/interview/plan/activate | draftRevisionId, expectedVersion | 200 active plan mới; chỉ draft cùng screening và approval hiện tại. |
| PATCH B/interview/plan | expectedVersion, durationMinutes, agenda, notes, questions (toàn bộ snapshot biên tập) | 200 activeVersion mới; atomic validate/save. |
| GET /interviews/compensation-policies | calculationDate | 200 `items` chứa policy cho ngày yêu cầu; ngày không hợp lệ → 422. |
| POST B/interview/compensation/calculate | calculation input | 200 preview input/policy/output/trace; không INSERT. |
| POST B/interview/compensation/calculations | calculation input như preview | 201 savedCalculationId; server tính lại và snapshot, không tin output client gửi. |
| GET B/interview/compensation/calculations | Không | 200 tối đa 100 snapshot gần nhất của đúng screening; chọn lại bản đã lưu để export sau khi mở lại trang. |
| POST B/interview/export | format=pdf/md, expectedVersion, includePii=false, reason?, calculationId?, questionsOnly=false | 200 binary/text file, content headers; server chỉ lấy dữ liệu DB đã lưu. `questionsOnly=true` chỉ nhận PDF, không PII/calculation. |

Dùng POST export vì cần options/reason và kiểm tra revision; không nhét PII vào query string. Auth và MIME được test qua app thật. Không tạo API public tải file lâu dài.

## 3. Shape cụ thể

### Reveal

Request: `{"reason":"interview_contact"}`.
POST reveal nhận interview_contact hoặc interview_preparation. Export nhận interview_export; legacy_contact_view và original_document_review do server đặt cho đường truy cập cũ.
Legacy reason do server đặt theo channel, không lấy free text chứa dữ liệu cá nhân.

Response:
```json
{
  "screeningId": "UUID",
  "maskedCode": "CAND-XXXX",
  "contact": {
    "fullName": "Tên ứng viên",
    "email": "Email đã có",
    "phone": null,
    "address": null,
    "linkedinUrl": null,
    "githubUrl": null
  },
  "auditId": "UUID"
}
```

Ví dụ minh họa response, không dùng dữ liệu này làm fixture thật. Phone/address/link null nếu không có; không tự điền từ LLM.

### Plan envelope

```json
{
  "screeningId": "UUID",
  "state": "ready",
  "activeVersion": 3,
  "sourceChanged": false,
  "activePlan": {
    "planId": "UUID",
    "revisionId": "UUID",
    "revisionNumber": 3,
    "source": "ai",
    "durationMinutes": 45,
    "agenda": [
      {"title":"Mở đầu","durationMinutes":5},
      {"title":"Năng lực và dự án","durationMinutes":25},
      {"title":"Xác minh và đãi ngộ","durationMinutes":10},
      {"title":"Kết thúc","durationMinutes":5}
    ],
    "notes": "",
    "questions": []
  },
  "draft": null,
  "job": null
}
```

questions trong ví dụ bỏ nội dung cho gọn; response ready thật phải có 5–8 câu đã validate.
Question fields: id, category, questionText, rationale, targetSkillOrGap, contextCitation (nullable string), citationSource (cv/jd/none), evaluationRubric {poor,acceptable,excellent}, orderIndex.
Category whitelist: technical_depth, missing_skill, timeline_verification, document_clarification, project_probe, compensation_expectation.
CitationSource lưu trong payload của interview_plan_revisions, cột context_citation giữ nguyên text khi materialize vào question cũ. Không thêm cột vào model nhóm.
Input chưa có trang → không trả pageNumber.

PATCH dùng snapshot đầy đủ để reorder atomic; id trong question payload là optional, không dùng làm khóa cập nhật DB. Server materialize lại bộ câu hỏi với UUID mới; revision cũ giữ snapshot để truy vết. Validate 5–8, thứ tự liên tục 0..N-1 và agenda tổng đúng duration. Citation người dùng sửa cũng được kiểm tra.

### Calculation

Input fields:
- direction: gross_to_net / net_to_gross; amount: Decimal string >=0; currency=VND; period=monthly.
- calculationDate: YYYY-MM-DD; policyId server đã publish. Server chọn version theo ngày và trả policy snapshot; client không truyền version.
- taxResidence=resident; employmentType=employment_contract.
- insuranceSalary: Decimal string; dependents >=0 integer; region và insurance applicability theo requiredFields của policy.
- Không nhận otherDeductions hoặc tax rate/bracket từ client. Các trường hợp giảm trừ đặc thù nằm ngoài phạm vi bản này.

Output: gross, net, employeeInsurance {social,health,unemployment,total}, employerInsurance, taxableIncomeBeforeDeductions, deductions, taxableIncome, pit, employerTotalCost, budgetStatus {within/over/below/unknown/currency_mismatch}, budgetDelta nullable, policy {id,version,effectiveFrom,effectiveUntil,rounding,sources,...}, input (bao gồm calculationDate), trace, assumptions, residual.
Tất cả trường tiền là string. Trace lưu input và policy snapshot khi user save, không có PII. savedCalculationId/calculationId là InterviewCompensationSnapshot.id; ngân sách chưa biết trả budgetStatus=unknown, budgetDelta=null. Không thay đổi bảng CompensationReconciliation.

Bản đầu chưa xác minh được policy cho ngày/case yêu cầu → báo không hỗ trợ, không tự lấy policy khác hoặc tự ước lượng tỷ lệ.

### Export

Request: `{"format":"pdf","expectedVersion":3,"includePii":false,"calculationId":null}`.
Có PII: includePii=true và reason=interview_export.
Headers: Content-Type application/pdf hoặc text/markdown; charset=utf-8; Content-Disposition attachment filename="interview_CAND-XXXX_v3.pdf"; Cache-Control no-store.
Chỉ export active version đã lưu. Client gửi version cũ → 409; không âm thầm lấy version mới. calculationId từ screening khác → 404.
Các export hội đồng không phát link public; file có contact ghi access audit trước khi trả bytes.
Nút header `Xuất PDF câu hỏi` gửi `{"format":"pdf","expectedVersion":3,"questionsOnly":true}`. File trả về dùng tên thật của ứng viên (UTF-8 `filename*`, ví dụ `Nguyễn Văn A.pdf`), và mục Ứng viên trong PDF cũng ghi tên thật. Server chỉ mở `full_name`, ghi audit `PII_DE_ANONYMIZED`; không xuất email/số điện thoại. Chỉ dùng active revision, không lấy draft chưa activate. Audit `INTERVIEW_EXPORTED` có metadata `questionsOnly=true` và `piiFields=["full_name"]`.

## 4. State machine

### Quyết định và eligibility

Dùng lại HITLStatus/derive_hitl_status; không sửa graph/enum Flow 5.

- non-final → HR final_shortlisted → eligible + pending generation cùng transaction.
- final_shortlisted → return/reject → không được GET/reveal/edit/calculate/export; pending job cancelled, running publish bị chặn.
- duyệt lại → approvalVersion mới, sinh draft mới nếu đã có active; không overwrite bản user đã sửa.
- fallback legacy final chỉ dùng để đọc và scan bù; job bảo đảm version/snapshot xác minh ở DB.

### Job và plan

- Generation job: pending → running → succeeded; running lỗi tạm → pending (backoff) hoặc failed; pending/running có thể cancelled. Job là bảng riêng, không dùng InterviewPlan.status làm trạng thái LLM.
- GET envelope state: not_generated / pending / running / failed / ready / ready_with_draft.
- Nếu active đã có mà regenerate lỗi: vẫn trả ready với job.state=failed; không mất bản đang dùng.
- sourceChanged=true khi input hash/approval khác active; chỉ revision phù hợp current approval được activate. Worker không ghi đè user edit sau snapshot.

## 5. Transactional event/job

Adapter đã triển khai:
- on_final_decision(db, screening, actor_id): chỉ ghi DB trong transaction của caller, không commit/network.
- protect_candidate / protect_resume: mã hóa persistence sau parsing trong transaction upload, không thay parser.
- access_contact: guard + decrypt + INSERT access audit, trả DTO; caller commit trước response. Legacy list/export truyền contact map riêng cho serializer.

Sự kiện Final Shortlist được lưu trực tiếp thành hàng interview_generation_jobs trong transaction quyết định, không có broker/event envelope riêng. Hàng lưu screening_id, approval_version, created_by_id và generation_key chứa prompt version; không PII.
generationKey initial:screeningId:approvalVersion:promptVersion; retry sử dụng job đã có/claim được; regenerate key gắn actor/screening/requestKey nên không tạo vô hạn khi double click. requestKey phải lưu cùng fingerprint request, replay cùng key khác body trả 409 IDEMPOTENCY_KEY_CONFLICT. Retry manual chỉ reset job failed trong cùng approval, không reset succeeded; initial khi đã ready trả active hiện tại thay vì sinh lại.
Worker có thể chạy nhúng trong FastAPI lifespan hoặc bằng `python -m src.workers.interview_worker`; xem [operations.md](operations.md). Pending job lưu trên interview_generation_jobs cùng transaction quyết định. Edit/activate/export dùng expectedVersion từ interview_plan_state.edit_version tăng monotonic, không reset khi đổi revision.
Không thêm broker/Celery chỉ cho ba US.

## 6. Tương thích các endpoint cũ

| Endpoint/response cũ | Hành vi cần giữ và sửa |
| --- | --- |
| GET screenings blindMode=true | Tiếp tục masked, không giải mã/audit PII không cần thiết. |
| GET screenings blindMode=false | Chỉ final có contact; hydrate vault; audit mỗi contact trong page, no-store. |
| GET screening detail includePii=false/true | Giữ shape hiện tại; mọi lần thực trả contact phải audit, cờ false không bypass. |
| GET passed-cv | Giữ PassedCVListResponse và focus points; contact từ vault, audit đã có được chuẩn hóa, không nhân đôi event. |
| CSV/XLSX | Chỉ final có contact; serializer nhận contact map; giữ blind và formula sanitization. |
| original-file | Giữ Final Gate; đọc mapping private từ archive, audit trước signed URL; không cấp URL bằng s3Key tùy ý của user. |
| propose/override/final/legacy mutation trả ScreeningDetail | Nếu response giữ contact cho final thì hydrate + access audit trước commit/return; nếu không contact, không tính là truy cập. |

Đường cũ không được tự đọc marker như contact thật. Không mutate ORM bằng plaintext để tái dùng serializer: truyền DTO/contact map riêng.

## 7. Errors thống nhất

| HTTP | code |
| --- | --- |
| 401 | Dùng lỗi auth hiện có |
| 404 | CAMPAIGN_NOT_FOUND / SCREENING_NOT_FOUND / INTERVIEW_RESOURCE_NOT_FOUND |
| 403 | CHECKER_ROLE_REQUIRED / INTERVIEW_NOT_FINAL_SHORTLISTED |
| 409 | CAMPAIGN_ARCHIVED / INTERVIEW_PLAN_VERSION_CONFLICT / INTERVIEW_DRAFT_STALE / IDEMPOTENCY_KEY_CONFLICT |
| 422 | INTERVIEW_PLAN_INVALID / COMPENSATION_POLICY_UNAVAILABLE / UNSUPPORTED_COMPENSATION_CASE / COMPENSATION_INPUT_INVALID / COMPENSATION_NON_CONVERGENCE |
| 503 | PII_VAULT_UNAVAILABLE / PII_AUDIT_UNAVAILABLE |

Worker generation_failed là job state trả trong GET 200, không dùng HTTP 503 cho polling. POST accepted 202; generate replay đã thành công 200. Không dùng cùng mã lúc 422 lúc 503 theo tùy chọn.

HTTP 404 từ provider LLM hiện luôn map sang job error `INTERVIEW_LLM_MODEL_NOT_FOUND` và failed; chưa phân biệt `openrouter/free` không có endpoint. Job thiếu nguồn CV/JD chưa có `INTERVIEW_SOURCE_INSUFFICIENT` riêng. Xem [review.md](review.md) để biết sai khác với thiết kế trước.

