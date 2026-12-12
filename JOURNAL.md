# Weekly Journal — Team P-113 (ScreeningAI · BO-01)

> Nhật ký theo tuần ghi nhận mục tiêu, kết quả hoàn thành đối chiếu theo lịch sử git thực tế, khó khăn kỹ thuật, giải pháp và bài học của cả 4 thành viên (`Tùng`, `Thành`, `Quyền`, `Minh`).

---

## Week 1: 17/11/2026 – 23/11/2026 — Dựng nền tảng, Auth, UC-02, Batch CV, Blind HITL & Vòng 2 lõi

### Mục tiêu tuần
- [x] Khởi tạo database PostgreSQL (Neon), SQLAlchemy 2.0 Async, Alembic migrations và hệ thống Auth (JWT + Refresh Cookie + Google OAuth).
- [x] Dựng khung Frontend React 19 + Vite + TypeScript + shadcn/ui và trang Dashboard/Auth.
- [x] Xây dựng đồng thời 4 luồng cốt lõi: UC-02 Bóc tách JD, Batch Upload CV + che PII, Blind Shortlist + XAI + HITL (US-15..18) và Vòng 2 Phỏng vấn + PII Vault + Gross↔Net (Flow 6).

### Đã hoàn thành
- **Tùng (`thanhtung578804`):** Khởi tạo schema PostgreSQL & Alembic (`fd610de`), Auth endpoints (`47c0e4f`, `2c1f88f`), khởi tạo Frontend (`32102a0`), upload & trích xuất CV hàng loạt (`7d380a0`), tách worker xử lý CV nền kèm widget tiến độ (`f9bf658`) và cơ chế tự sửa trích dẫn 1-pass cho kế hoạch phỏng vấn (`4aa497e`).
- **Thành (`thanh211124` / `thanhtmhe186559`):** Hoàn thiện luồng Upload JD & bóc tách tiêu chí (`caf0c67`, `5d90c11`), viết `README.md` đầu tiên và báo cáo AI Eval Vòng 2 với 11/12 case đạt (`76e5d51`).
- **Quyền (`manhquyenkma`):** Triển khai Blind Shortlist Grid, Side-by-Side XAI, đề xuất/override và Final HITL Gate (`7fd93b2`), siết chặt chế độ ẩn danh phía server (`f7fa940`), cô lập workspace Shortlist (`42dfb14`).
- **Minh (`minh17023`):** Thiết kế và hoàn thành luồng Phỏng vấn Vòng 2, kho mã hóa PII Vault AES-256-GCM và engine tính lương `Decimal` (`35929de`), cấu hình `.env.example` (`fa4e92b`).

### Khó khăn & Giải pháp
| Khó khăn | Giải pháp | Kết quả |
|---|---|---|
| Upload nhiều CV cùng lúc làm nghẽn request HTTP chính | Tách bảng hàng đợi `cv_extraction_batches`/`items` và worker xử lý bất đồng bộ (`f9bf658`) | Upload trả `202 Accepted` tức thì, UI cập nhật tiến độ realtime |
| LLM sinh câu hỏi phỏng vấn đôi khi trích dẫn sai câu trong CV/JD | Bổ sung bước kiểm tra nguyên văn + 1 lượt self-repair (`4aa497e`) | Loại bỏ trích dẫn bịa trước khi lưu revision |
| Chênh lệch cấu trúc tài khoản/lưu PII giữa các luồng | Chuẩn hóa bảng `candidate_pii_vault` tách rời và dùng mã `CAND-xxxx` xuyên suốt trước Final Gate | Đảm bảo 0% lộ PII sang LLM và frontend trước chốt |

### Bài học
- Tách sớm hợp đồng API và phạm vi dữ liệu giữa Maker (Recruiter) và Checker (HR Manager) giúp 4 thành viên làm song song 4 nhánh mà ít xung đột merge.
- Cần giữ mọi phép tính số học (điểm sàng lọc, năm kinh nghiệm, lương Gross/Net) trong Python để tránh LLM sai số.

### Kế hoạch tuần sau
- [x] Siết RBAC, Optimistic Locking, Redaction PDF qua R2 pre-signed URLs và triển khai LangGraph + RAG `pgvector`.

---

## Week 2: 24/11/2026 – 30/11/2026 — LangGraph, RAG `pgvector`, Hybrid OCR, Email `.ics` & CI/CD

### Mục tiêu tuần
- [x] Chuẩn hóa điều phối AI bằng LangGraph (`screening_graph` & `interview_graph`), RAG `pgvector` và bảo mật PDF che đen PII.
- [x] Bổ sung Hybrid OCR cho PDF scan & ảnh CV/chứng chỉ; kiểm tra tính hợp lệ chứng chỉ đính kèm.
- [x] Hoàn thiện xuất phiếu PDF tiếng Việt, gửi thư mời phỏng vấn kèm lịch `.ics` và thiết lập GitHub Actions CI + script deploy EC2.

### Đã hoàn thành
- **Tùng (`thanhtung578804`):** Nhúng worker vào FastAPI lifespan (`7a2e9e5`), tái thiết kế Navbar & Dashboard (`2e0ccb9`), preview PDF đã che PII qua R2 pre-signed URL (`5b6462d`), chống ReDoS & race condition (`f46bfb0`, `d1a5d5f`), tách quyền Recruiter vs HR Manager (`eca464e`), xây thư viện Standard JD với `pgvector` & làm cứng PDF redactor (`a79b80b`), điều phối LangGraph + tỉa dẫn chứng sai (`d051d35`), thêm Hybrid OCR Tesseract + OpenAI Vision (`d6af159`), cô lập hàng đợi worker theo môi trường `SKIP LOCKED` (`6143d30`), thiết lập CI self-hosted & `deploy_ec2.sh` (`d1ff39b`, `483b84b`).
- **Thành (`thanh211124`):** Gợi ý benchmark JD chuẩn từ `pgvector` và tự động đóng đợt quá hạn (`1d0c08c`), kiểm tra chứng chỉ đính kèm/link/hạn chứng chỉ (`81d97fc`), xóa sạch URL/link ngoài trong PDF ẩn danh (`1f23be4`).
- **Quyền (`manhquyenkma`):** Tách rõ thao tác Maker vs Checker (`045ee2f`), làm mới giao diện shortlist card & luồng gửi email phỏng vấn stateless (`e1de452`), trả `X-Request-ID` khi lỗi (`314d2a7`), sửa modal gửi email (`5668567`).
- **Minh (`minh17023`):** Sửa câu hỏi phỏng vấn & xuất phiếu PDF thẩm mỹ (`6e2924e`, `bbe2928`), bổ sung `ManagerPreference` (`e73edde`), widget trạng thái tạo câu hỏi (`480424d`, `41f6113`).

### Khó khăn & Giải pháp
| Khó khăn | Giải pháp | Kết quả |
|---|---|---|
| CV dạng scan hoặc ảnh chụp chứng chỉ không có text layer | Bổ sung `ocr_service.py` chạy Tesseract trước và fallback sang OpenAI Vision nếu ít chữ (`d6af159`) | Đọc được cả CV scan, ảnh chụp chứng chỉ tiếng Việt/Anh |
| Môi trường dev local và EC2 trỏ chung Neon DB làm worker tranh nhau lấy job | Thêm `worker_queue_scope` (`prod` vs `dev`) và `FOR UPDATE SKIP LOCKED` (`6143d30`) | Hàng đợi prod và dev chạy độc lập, không giẫm chân nhau |
| PDF sau khi che PII vẫn còn hyperlink ẩn chứa email/GitHub | Chặn và xóa toàn bộ link annotation & URL trong `pdf_redactor.py` (`1f23be4`) | Bản PDF ẩn danh sạch tuyệt đối thông tin liên hệ |

### Bài học
- PyMuPDF khi chạy đa luồng cần cẩn trọng về thread-safety và tách `to_thread` hợp lý để không block event loop FastAPI.
- CI cần dựng container `pgvector/pgvector:pg16` tạm thay vì chạm vào Neon DB dùng chung.

### Kế hoạch tuần sau
- [x] Xây dựng cổng Admin Console tách biệt, đo lường AI Cost Analytics, hoàn thiện bộ AI Evaluation & Production Readiness.

---

## Week 3: 01/12/2026 – 07/12/2026 — Admin Console, AI Cost Telemetry, Batch Context & Production Eval

### Mục tiêu tuần
- [x] Khóa đăng ký công khai, tách cổng Admin Console quản lý Users, RAG Governance và AI Costs (kèm đồng bộ hóa đơn OpenAI).
- [x] Hoàn thiện đánh giá Production Readiness (Evaluation Metrics, Guardrails, Reliability, Cost & Performance).
- [x] Thêm tính năng lọc ngữ cảnh theo lô (`Batch Context Filtering`) và tối ưu trải nghiệm XAI / Phỏng vấn.

### Đã hoàn thành
- **Tùng (`thanhtung578804`):** Khóa đăng ký công khai & cô lập Admin login (`6b7d78e`), telemetry chi phí AI + đồng bộ OpenAI Billing API (`2ac3794`), REST API & UI trọn bộ Admin Console Users/RAG/AI Costs (`629ef26`, `9424e32`), thiết kế lại giao diện Dashboard & Auth theo thương hiệu ScreeningAI (`c984490`), thêm tính năng Batch Context Filtering (Soft/Strict) & gọn hóa UI XAI (`80f0f1e`, `2eba73d`).
- **Thành (`thanh211124`):** Hoàn thiện bộ eval Vòng 1 (`eval/screening/`), tăng cường guardrails chống prompt injection EN/VI và xuất báo cáo `eval/PRODUCTION_READINESS.md` (`55a448f` — 17/17 ngưỡng đạt, chi phí `$0.00047/CV`).
- **Quyền (`manhquyenkma`):** Tối ưu tốc độ/chi phí, sửa thanh cuộn modal phỏng vấn và readiness check (`0bfcec4`).
- **Minh (`minh17023`):** Sửa sinh `requestKey` trên cả HTTP/HTTPS (`f2de5b0`), cập nhật giao diện & thanh trạng thái phân hệ Phỏng vấn (`95cddb4`, `5c0edfd`).

### Khó khăn & Giải pháp
| Khó khăn | Giải pháp | Kết quả |
|---|---|---|
| Cần kiểm soát ngân sách và đối chiếu token thực tế với hóa đơn OpenAI | Thêm bảng `ai_usage_logs` + tích hợp `/v1/organization/costs` qua `OPENAI_ADMIN_API_KEY` (`2ac3794`) | Admin theo dõi chi phí từng model, đợt tuyển và chi tiêu thực tế |
| Batch Context cho phép gõ prompt tự do tiềm ẩn nguy cơ injection hoặc thiên kiến | Áp dụng kiểm duyệt 2 lớp (deterministic pattern + moderation) bảo vệ dữ liệu (`80f0f1e`) | Ngăn lạm dụng lọc trái quy định hoặc chèn lệnh |

### Bài học
- Chạy AI Evaluation định lượng với LLM thật (lặp 3 lần) giúp phát hiện sớm các điểm yếu thực tế (vd. AI bỏ sót kỹ năng ưu tiên ở OJT hoặc TC12 cảnh báo bất thường ở Vòng 2) thay vì chỉ tin test mock.

### Kế hoạch tuần sau
- [x] Tối ưu tốc độ trích xuất CV, sửa lỗi UI còn sót, đồng bộ tài liệu nộp dự án (Architecture, Spec, Testing, Worklog, README) và hoàn thiện video demo / pitch deck.

---

## Week 4: 08/12/2026 – 12/12/2026 — Tối ưu Hiệu năng, Bảo mật Regex, Sửa lỗi UI & Hoàn thiện Tài liệu

### Mục tiêu tuần
- [x] Vá nguy cơ ReDoS (Catastrophic Backtracking) trên regex kiểm duyệt Batch Context.
- [x] Tăng tốc pipeline trích xuất CV, sửa lỗi vòng quay loading bị kẹt sau khi batch xong, đồng bộ UI tab Sàng lọc với Shortlist và code-split routes.
- [x] Chuẩn hóa tài khoản demo nội bộ (`seed_hr_manager.py`), cập nhật toàn bộ tài liệu kiến trúc, đặc tả, kiểm thử, nhật ký và tài liệu trình bày.

### Đã hoàn thành
- **Tùng (`thanhtung578804`):** Loại bỏ nguy cơ ReDoS trong `batch_context_service.py` (`a5762ff`), tăng tốc pipeline trích xuất CV và sửa xử lý hoàn tất lô / gia hạn lease (`e5d0981`), chuyển toàn bộ import `fitz` sang `pymupdf` (`0f42e6e`), khắc phục spinner trích xuất bị kẹt & giữ polling nền (`3e7b0f5`), đồng bộ giao diện tab Sàng lọc ứng viên với Shortlist + code-split routes (`19caa79`), cô lập settings test auth/campaign khỏi `.env` local (`3c107d3`), bổ sung `scripts/seed_hr_manager.py` và làm sạch `login-form.tsx`.
- **Cả nhóm (Tổng kết hồ sơ nộp):** Rà soát và đồng bộ tài liệu kiến trúc (`ARCHITECTURE.md`, `docs/architecture_diagram.md`), đặc tả thiết kế (`docs/SPEC_AND_DESIGN.md`), tài liệu kiểm thử (`docs/TESTING.md`), `WORKLOG.md`, `JOURNAL.md` và `README.md`.

### Khó khăn & Giải pháp
| Khó khăn | Giải pháp | Kết quả |
|---|---|---|
| Mẫu regex `.{0,45}` lồng nhiều nhóm tùy chọn có thể gây CPU cao (ReDoS) | Rút gọn biên định lượng, tách pattern rõ ràng trong `_EXTRA_INJECTION_PATTERNS` (`a5762ff`) | Loại bỏ nguy cơ backtracking trên chuỗi dài |
| Batch extraction hoàn tất nhưng UI đôi khi vẫn xoay spinner chờ | Đồng bộ điều kiện hoàn thành batch và tách trạng thái polling nền (`3e7b0f5`) | Đóng tiến trình sạch sẽ và tự động cập nhật số liệu đợt |

### Bài học
- Code-splitting các trang Admin Console và tối ưu concurrency extraction giúp cải thiện rõ rệt cả trải nghiệm người dùng lẫn thời gian xử lý lô CV lớn.
- Tài liệu kiến trúc và nhật ký cần đồng bộ liên tục với mã nguồn (`Code Wins`) trước khi đóng gói sản phẩm cuối kỳ.
