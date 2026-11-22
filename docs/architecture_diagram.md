# Architecture diagram — BO-01 AI Screening Agent

> **Phạm vi:** Sơ đồ thành phần và luồng dữ liệu cho hệ thống sàng lọc CV theo JD. **Hiện trạng** phản ánh mã nguồn trong `src/`, `P-113-frontend/` và Docker Compose. **Thiết kế đích** phản ánh [Project Brief](01_Project_Brief_BO01.md) và [PRD v1](02_PRD_v1_BO01.md); các khối đích chưa mặc nhiên là tính năng đã triển khai.

[Mở hai sơ đồ để chỉnh sửa trong draw.io](diagrams/architecture-diagrams.drawio). File gồm hai trang **Hiện trạng** và **Kiến trúc đích**; các hình dưới đây dùng để xem nhanh trong Markdown.

## 1. Hiện trạng trong repository

![Sơ đồ kiến trúc hiện trạng BO-01](diagrams/architecture-current.svg)

| Thành phần | Trạng thái và trách nhiệm |
| --- | --- |
| Frontend | React/Vite, React Router và Axios client; hiện có giao diện xác thực, dashboard, settings. Access token được giữ trong `localStorage`. Chưa có màn hình upload/chấm CV. |
| Caddy | Phục vụ SPA và chuyển `/api/*` đến backend trong cấu hình Docker Compose hiện có. |
| FastAPI Auth | Đăng ký, đăng nhập, Google login, refresh/logout và `/me`; dùng JWT access token, refresh token lưu dạng hash trong PostgreSQL và cookie HttpOnly. |
| FastAPI Chat | `/api/v1/chat`, `/api/v1/chat/resume`, `/api/v1/status`; frontend hiện chưa có màn hình chat kết nối các route này. Các route chat hiện không dùng dependency xác thực/phân quyền. |
| LangGraph | Vòng ReAct có guardrail, giới hạn số vòng, tool registry và `interrupt()` cho tool rủi ro. `MemorySaver` chỉ giữ checkpoint trong bộ nhớ tiến trình. |
| LLM và tools | `reason` dùng model classify, `finalize` dùng model generate. Knowledge lookup, MCP transport và gửi email hiện là mô phỏng; `calculate` là tool tính biểu thức mẫu. |
| PostgreSQL | Auth routes dùng `users`, `refresh_tokens`. Các model/bảng cho JD, CV, screening, HITL, interview và audit đã được khai báo, nhưng chưa có API/nghiệp vụ xử lý tương ứng. |

**Luồng hiện có:** Trình duyệt gọi `/api/auth/*` để xác thực; FastAPI đọc/ghi PostgreSQL và trả access token cùng refresh cookie. API chat có thể được gọi từ API client với `message` và `session_id`, chạy graph, gọi LLM/tool khi cần rồi trả `response`, `analysis`, `session_id`. Khi tool `send_email` mô phỏng được chọn, graph tạm dừng; client gọi `/api/v1/chat/resume` với cùng `session_id` và `approve` hoặc `reject`. Đây **không phải** cổng phê duyệt shortlist hai cấp của BO-01.

## 2. Kiến trúc đích BO-01 (theo PRD, cần triển khai)

![Sơ đồ kiến trúc đích BO-01 theo PRD](diagrams/architecture-target.svg)

### Trách nhiệm các thành phần đích

| Thành phần | Dữ liệu vào → ra | Ranh giới quan trọng |
| --- | --- | --- |
| JD parser/config | JD PDF/DOCX hoặc văn bản → tiêu chí, kỹ năng, trọng số đã khóa | HR Manager quản lý cấu hình trọng số. |
| Document ingestion | CV/chứng từ → văn bản, metadata, hash, liên kết hồ sơ | Xử lý theo lô, phát hiện trùng và tái dùng kết quả theo hash; file gốc lưu object storage, PostgreSQL giữ tham chiếu và trạng thái. |
| PII redactor | Văn bản gốc → văn bản ẩn danh + dữ liệu định danh tách riêng | Không chuyển PII sang bước AI chấm điểm; việc mở khóa phải được phân quyền và ghi audit. |
| AI extraction + matching | CV đã ẩn danh, JD, taxonomy, preference → JSON có bằng chứng và độ khớp | `evidence_quote` và số trang phải được code đối chiếu với văn bản CV nguồn. Chứng từ chỉ vào bước đối soát có quyền hạn. |
| Deterministic engine | Dữ liệu đã xác minh + trọng số → điểm và cờ cảnh báo | Tính kinh nghiệm, GPA, hạn chứng chỉ và tổng điểm bằng code, không để LLM làm số học. |
| Review/shortlist | Ranking ẩn danh + giải thích → đề xuất của Recruiter, quyết định hoặc trả lại của HR Manager | AI không tự chốt tuyển/loại hoặc gửi email; lưu lý do override và audit bất biến. |
| Interview/compensation | Shortlist đã được duyệt → kế hoạch, câu hỏi, phép tính đãi ngộ/ngân sách | Chỉ chạy sau cổng phê duyệt cuối; dữ liệu lương không tham gia điểm sàng lọc vòng 1. |

### Luồng dữ liệu một đợt sàng lọc

1. HR Manager tạo/chốt trọng số và tiêu chí cho JD; hệ thống lưu cấu hình cùng phiên bản sử dụng để chấm.
2. Recruiter tải CV và chứng từ. Ingestion ghép file, tính hash chống trùng/cache, trích xuất văn bản trực tiếp hoặc OCR, giữ file gốc trong object storage.
3. PII được tách khỏi nội dung chấm điểm. Chỉ bản CV đã ẩn danh đi đến AI extraction; dữ liệu định danh nằm ở kho mã hóa có phân quyền. Văn bản nguồn chỉ dùng nội bộ để kiểm chứng bằng chứng và đối soát chứng từ.
4. AI trả trường có `evidence_quote` và `page_number`. Code kiểm tra trích dẫn với CV nguồn và đối soát với chứng từ; thông tin không có bằng chứng hợp lệ bị loại hoặc gắn cờ.
5. Semantic matching so kỹ năng với JD/taxonomy và manager preference. Deterministic engine tính điểm từng trụ cột, điểm tổng và cờ ngoại lệ; lưu kết quả trong PostgreSQL. Lương không tham gia điểm vòng 1.
6. UI hiện bảng xếp hạng ẩn danh và giải thích. Recruiter đề xuất shortlist/loại/override; HR Manager duyệt, bác bỏ hoặc trả về chờ sơ duyệt. Mọi thay đổi điểm, quyết định và mở khóa PII được ghi audit bất biến.
7. Chỉ hồ sơ `FINAL_SHORTLISTED` mới vào bước lập kế hoạch, sinh câu hỏi và tính đãi ngộ/ngân sách vòng phỏng vấn. Liên hệ ứng viên cần lệnh phê duyệt riêng theo chính sách sản phẩm.

**Mức độ triển khai:** Repository hiện có model SQLAlchemy và migration cho nhiều thực thể BO-01, cùng các setting cho storage/batch. Chưa thấy API upload JD/CV, OCR, redaction, pgvector query, engine chấm điểm, giao diện ranking hoặc workflow phê duyệt shortlist. Vì vậy sơ đồ mục 2 là thiết kế, không phải luồng đang vận hành.

## 3. Các điểm cần đồng bộ giữa PRD và code

| Chủ đề | PRD / kiến trúc đích | Repository hiện tại |
| --- | --- | --- |
| Frontend | PRD ghi Next.js App Router. | Ứng dụng thực tế là React + Vite + React Router; sơ đồ hiện trạng dùng stack này. Cần chốt lại PRD hoặc quyết định đổi frontend. |
| PII | `candidates` chỉ có mã ẩn danh; PII mã hóa trong `candidate_pii_vault` riêng. | `candidates` hiện có `full_name`, `email`, `phone`, ngày sinh, giới tính, địa chỉ; migration chưa có vault. Chưa thể xem là đã đáp ứng blind screening/bảo vệ PII. |
| Công thức điểm | 3 trụ cột kỹ năng, kinh nghiệm, học vấn; trọng số theo 2 chế độ tuyển dụng, không xét lương ở vòng 1. | `job_descriptions.weights` mặc định có 4 trọng số, gồm `domain_weight`; `screenings.flags` có `salary_expectation_exceeded`. Chưa có engine tính điểm BO-01. |
| Trạng thái duyệt | `PENDING_REVIEW` → đề xuất của Recruiter → `FINAL_SHORTLISTED` / `FINAL_REJECTED`, có thể trả lại chờ sơ duyệt. | Enum `screening_stage` chỉ có `new`, `screened`, `shortlisted`, `rejected`, `interview_scheduled`, `hired`; bảng `hitl_reviews` đã có nhưng chưa có API/workflow hai cấp. HITL trong graph chỉ duyệt tool demo. |
| Vector/RAG | Embedding và pgvector trên PostgreSQL để tra JD mẫu, taxonomy, manager preference. | Migration V1 chưa tạo extension/cột vector; `search_knowledge` và MCP lookup là mock. `chroma_persist_dir` mới là setting, chưa chứng minh có vector store chạy thật. |
| File và audit | Chứng từ đi cùng CV; object storage; audit log chỉ ghi thêm. | Có `resumes.storage_path`, bảng `audit_logs` và setting storage, nhưng chưa có upload/storage service hay cơ chế DB bảo đảm audit bất biến. |
| Triển khai | PRD nêu Vercel/Render/Neon như hướng triển khai. | Docker Compose hiện dùng Caddy + FastAPI + PostgreSQL container; `DATABASE_URL` có thể trỏ Neon. Sơ đồ hiện trạng mô tả Compose, không khẳng định đã deploy công khai. |

Các chênh lệch trên là việc cần thống nhất trước khi coi sơ đồ đích là kiến trúc đã hoàn thành; tài liệu này không thay đổi yêu cầu sản phẩm hoặc mã nguồn.

## Nguồn đối chiếu

- Hiện trạng: `src/main.py`, `src/api/auth.py`, `src/api/routes.py`, `src/agents/graph.py`, `src/agents/tools/`, `src/models/`, `migrations/V1__init_schema.sql`, `P-113-frontend/src/routes/index.tsx`, `P-113-frontend/src/api/client.ts`, `docker-compose.yml`.
- Thiết kế đích: [Project Brief](01_Project_Brief_BO01.md), [PRD v1](02_PRD_v1_BO01.md).
