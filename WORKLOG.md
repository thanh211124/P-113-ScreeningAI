# Worklog & Architecture Decision Records — Team P-113 (ScreeningAI · BO-01)

> Nhật ký công việc tổng hợp theo lịch sử triển khai thực tế của nhóm P-113 (`17/11/2026` – `12/12/2026`) cùng các quyết định kiến trúc cốt lõi (ADR).

---

## 1. Nhật ký Công việc theo Ngày

### 2026-11-17 → 2026-11-19 | Khởi tạo nền tảng, DB, Auth, UC-02 & Batch Upload
| Member | Task | Status | Output |
|---|---|---|---|
| **Tùng** | Khởi tạo DB Neon PostgreSQL, models, Alembic `V1` & `.env.example` | ✅ Done | Commits `fd610de`, `d0296b2` |
| **Tùng** | Xây dựng API Auth (`register`, `login`, `google`, `refresh`, `logout`) & khởi tạo Frontend React/Vite | ✅ Done | Commits `47c0e4f`, `32102a0`, `2c1f88f` |
| **Thành** | Triển khai UC-02 Upload JD & AI bóc tách 4 nhóm tiêu chí | ✅ Done | Commits `caf0c67`, `5d90c11` |
| **Tùng** | Upload CV hàng loạt (PDF/DOCX/ZIP) & trích xuất tách PII | ✅ Done | Commit `7d380a0` |

**Tổng kết:** Hoàn thành khung ứng dụng full-stack và 2 phân hệ đầu vào (UC-02 JD & Upload Batch CV).

---

### 2026-11-20 → 2026-11-23 | Blind Shortlist, HITL, Phỏng vấn Vòng 2 & Eval Vòng 2
| Member | Task | Status | Output |
|---|---|---|---|
| **Quyền** | Blind Shortlist Grid, Side-by-Side XAI, Propose/Override & Final HITL Gate (US-15..18) | ✅ Done | Commits `7fd93b2`, `f7fa940`, `42dfb14` |
| **Minh** | Vòng 2 (UC-09 PII Vault AES-GCM, UC-22 kế hoạch 45p, UC-08 Gross↔Net Decimal) | ✅ Done | Commit `35929de` |
| **Thành** | Viết `README.md` đầu tiên & chạy AI Eval Vòng 2 (`11/12` case PASS) | ✅ Done | Commit `76e5d51`, `eval/results/interview_round2/REPORT.md` |
| **Tùng** | Tách `screening_worker` xử lý nền + widget tiến độ & 1-pass self-repair trích dẫn Vòng 2 | ✅ Done | Commits `f9bf658`, `4aa497e` |

**Tổng kết:** Hoàn chỉnh mạch nghiệp vụ khép kín từ sàng lọc mù đến phỏng vấn Vòng 2 có bằng chứng eval thực tế.

---

### 2026-11-24 → 2026-11-26 | LangGraph, RAG `pgvector`, RBAC & Xuất PDF
| Member | Task | Status | Output |
|---|---|---|---|
| **Tùng** | Atomic Optimistic Locking HITL, nhúng `interview_worker` trong lifespan & làm mới Dashboard/Navbar | ✅ Done | Commits `cbe66f5`, `7a2e9e5`, `2e0ccb9` |
| **Tùng** | Xem trước PDF đã che PII qua Cloudflare R2 pre-signed URLs & tách quyền Recruiter/HR Manager | ✅ Done | Commits `5b6462d`, `eca464e` |
| **Quyền** | Tách rạch ròi thao tác Checker Final Gate và Maker Propose trên UI | ✅ Done | Commit `045ee2f` |
| **Minh** | Sửa câu hỏi phỏng vấn và nâng cấp giao diện xuất phiếu PDF (`reportlab`) | ✅ Done | Commits `6e2924e`, `bbe2928` |
| **Tùng** | Xây thư viện Standard JD trên `pgvector` + điều phối LangGraph 6-Node (`screening_graph.py`) | ✅ Done | Commits `a79b80b`, `d051d35` |

**Tổng kết:** Nâng cấp lõi AI sang kiến trúc LangGraph + RAG `pgvector` và khóa chặt an toàn PII trên cả file PDF lẫn giao diện.

---

### 2026-11-27 → 2026-11-30 | Hybrid OCR, Chứng chỉ, Email `.ics` & CI/CD EC2
| Member | Task | Status | Output |
|---|---|---|---|
| **Tùng** | Triển khai Hybrid OCR (`Tesseract + OpenAI Vision`), hỗ trợ upload ảnh CV & cô lập hàng đợi `SKIP LOCKED` | ✅ Done | Commits `d6af159`, `305d9ab`, `6143d30` |
| **Tùng** | Thiết lập GitHub Actions CI (`self-hosted team-113`) & script tự động deploy EC2 | ✅ Done | Commits `d1ff39b`, `3269464`, `483b84b` |
| **Thành** | Gợi ý benchmark JD từ `pgvector`, tự động đóng đợt quá hạn, kiểm tra chứng chỉ & xóa URL trong PDF | ✅ Done | Commits `1d0c08c`, `81d97fc`, `1f23be4` |
| **Minh** | Bổ sung `ManagerPreference` cá nhân hóa câu hỏi & widget theo dõi trạng thái sinh câu hỏi | ✅ Done | Commits `e73edde`, `480424d`, `41f6113` |
| **Quyền** | Thiết kế lại shortlist card, thêm luồng gửi email phỏng vấn `.ics` stateless & sửa modal | ✅ Done | Commits `e1de452`, `314d2a7`, `5668567` |

**Tổng kết:** Đưa hệ thống đạt độ phủ đa định dạng (OCR ảnh/scan), giao tiếp ứng viên qua `.ics` và tự động hóa CI/CD.

---

### 2026-12-01 → 2026-12-07 | Admin Console, AI Cost Telemetry, Batch Context & Production Eval
| Member | Task | Status | Output |
|---|---|---|---|
| **Minh** | Chuẩn hóa `requestKey` HTTP/HTTPS & cập nhật thanh trạng thái giao diện Vòng 2 | ✅ Done | Commits `f2de5b0`, `95cddb4`, `5c0edfd` |
| **Tùng** | Khóa đăng ký công khai, bổ sung Telemetry + OpenAI Billing Sync & xây trọn Admin Console (Users/RAG/Costs) | ✅ Done | Commits `6b7d78e`, `2ac3794`, `629ef26`, `9424e32` |
| **Thành** | Xây bộ eval Vòng 1 (`eval/screening/`), chống Prompt Injection & xuất báo cáo `eval/PRODUCTION_READINESS.md` | ✅ Done | Commit `55a448f` (`17/17` ngưỡng đạt) |
| **Tùng** | Thiết kế lại Dashboard/Auth, triển khai Batch Context Filtering (Soft/Strict) & tinh gọn XAI UI | ✅ Done | Commits `c984490`, `80f0f1e`, `2eba73d` |
| **Quyền** | Tối ưu tốc độ/chi phí, sửa scroll modal phỏng vấn & readiness check | ✅ Done | Commit `0bfcec4` |

**Tổng kết:** Hoàn thiện quản trị doanh nghiệp (Admin Console, AI Cost Analytics) và nghiệm thu bộ chỉ số Production Readiness.

---

### 2026-12-08 → 2026-12-12 | Bảo mật ReDoS, Tối ưu Extract, Seed HR & Đồng bộ Tài liệu
| Member | Task | Status | Output |
|---|---|---|---|
| **Tùng** | Chống ReDoS trong kiểm duyệt Batch Context, tăng tốc pipeline trích xuất CV & chuyển hoàn toàn sang `pymupdf` | ✅ Done | Commits `a5762ff`, `e5d0981`, `0f42e6e` |
| **Tùng** | Sửa lỗi spinner trích xuất bị kẹt, đồng bộ tab Sàng lọc với Shortlist, code-split routes & cô lập config test | ✅ Done | Commits `3e7b0f5`, `19caa79`, `3c107d3` |
| **Tùng** | Seed tài khoản `hr@company.local` (`seed_hr_manager.py`), làm sạch `login-form.tsx` & chuẩn hóa bộ tài liệu nộp dự án | ✅ Done | `scripts/seed_hr_manager.py`, `docs/`, `README.md`, `JOURNAL.md`, `WORKLOG.md` |

**Tổng kết:** Hệ thống đạt trạng thái ổn định (`410` test cases, `0` lỗi lint/typecheck) với đầy đủ tài liệu kiến trúc, đặc tả và kiểm thử.

---

## 2. Architecture Decision Records (ADR)

### `[ADR-001]` No LLM Arithmetic — Tách biệt chấm ngữ nghĩa và tính toán xác định
- **Context:** LLM thường tính sai tổng trọng số, nhầm số năm kinh nghiệm hoặc sai số khi tính thuế TNCN/BHXH.
- **Options:** (1) Giao toàn bộ cho LLM; (2) LLM chỉ trả điểm thành phần + trích dẫn, code Python tính tổng và lương.
- **Decision:** Chọn **(2)**. `screening_graph.py` tính điểm tổng & verdict; `compensation_calculator.py` dùng kiểu `Decimal` theo biểu thuế VN `2026`.
- **Consequences:** Kết quả điểm và lương nhất quán 100%, không bị thao túng bởi prompt injection kiểu *"chấm 100 điểm"*.

### `[ADR-002]` Zero PII to LLM & AES-256-GCM PII Vault
- **Context:** Cần chống thiên kiến trong sàng lọc Vòng 1 và bảo vệ thông tin cá nhân ứng viên khi gọi OpenAI API.
- **Options:** (1) Che tên trên UI nhưng gửi CV gốc cho LLM; (2) Tách PII ngay lúc nhập liệu, che đen PDF bằng `PyMuPDF` và mã hóa vault riêng.
- **Decision:** Chọn **(2)** (`cv_parser.py`, `pdf_redactor.py`, `pii_vault.py`). Chỉ mở PII sau `FINAL_SHORTLISTED` kèm bản ghi `PII_UNMASK` vào `audit_logs`.
- **Consequences:** Tỉ lệ rò rỉ PII tới LLM đạt `0%` trong đánh giá thực tế; đáp ứng chuẩn kiểm toán nội bộ.

### `[ADR-003]` Dual Durable Workers trên PostgreSQL với `FOR UPDATE SKIP LOCKED`
- **Context:** Batch upload 100 CV (có OCR) và gọi `gpt-4o` sinh kế hoạch Vòng 2 tốn nhiều giây, dễ timeout HTTP và có rủi ro đụng độ khi chạy nhiều môi trường cùng trỏ Neon DB.
- **Options:** (1) Thêm Redis/Celery; (2) Dùng bảng hàng đợi PostgreSQL (`cv_extraction_*`, `interview_generation_jobs`) với lease, `FOR UPDATE SKIP LOCKED` và `worker_queue_scope`.
- **Decision:** Chọn **(2)** để giảm hạ tầng vận hành mà vẫn bền bỉ khi restart hoặc retry.
- **Consequences:** Dễ triển khai trên 1 container/EC2, có cô lập hàng đợi `prod`/`dev` an toàn.

### `[ADR-004]` Hybrid OCR (`Tesseract` → `OpenAI Vision`) & `pgvector` Standard JD RAG
- **Context:** Nhiều CV thực tế là PDF scan hoặc ảnh chứng chỉ không đọc được bằng parser thường; ngoài ra chấm CV cần chuẩn tham chiếu ngành/cấp bậc.
- **Options:** (1) Chỉ hỗ trợ PDF text; (2) Tesseract ưu tiên cục bộ, chỉ fallback OpenAI Vision khi mật độ chữ thấp, kết hợp thư viện JD chuẩn `pgvector (1536d)`.
- **Decision:** Chọn **(2)** (`ocr_service.py`, `jd_rag_service.py`).
- **Consequences:** Xử lý được CV scan/ảnh mà vẫn kiểm soát tốt chi phí LLM (`~$0.00047/CV`).

### `[ADR-005]` Tách biệt Admin Console & Khóa Đăng ký Công khai
- **Context:** Ứng dụng Back Office doanh nghiệp không thể để người ngoài tự tạo tài khoản và xem dữ liệu tuyển dụng/ứng viên nội bộ.
- **Options:** (1) Cho đăng ký tự do với role Recruiter; (2) Tắt đăng ký công khai mặc định (`ALLOW_PUBLIC_REGISTRATION=false`) và xây cổng `/admin` riêng cho System Admin cấp tài khoản, quản trị RAG & chi phí AI.
- **Decision:** Chọn **(2)** (`src/api/admin.py`, `P-113-frontend/src/pages/admin/`).
- **Consequences:** Bảo mật chặt chẽ theo mô hình doanh nghiệp và tách biệt giao diện vận hành vs quản trị hệ thống.
