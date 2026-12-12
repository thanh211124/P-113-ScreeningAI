# 🎨 WIREFRAME & UI FLOW — BO-01: AI SCREENING AGENT

## Liên kết Figma & Ghi chú Đồng bộ Hiện hành

- **Figma UI Design:** https://www.figma.com/design/mbwBDCZeUkfMj9cQkBd5fN?node-id=1-3&autoplay-code-preview=1-3&code-import-attempt-id=c10b7d6c956ce836e9b6a2c9658df61b5ec2981fe808c3501227e8a6ff07c4a8&code-import-node-id=1-3&code-import-surface=code_layer
- **FigJam Flow Board:** https://www.figma.com/board/jIvrbO1F4A9AYEBDACE7Lu?utm_source=other&utm_content=edit_in_figjam&oai_id=&request_id=f9b25da4-f938-47d1-91f0-63d489d6541d

> [!IMPORTANT]
> Tài liệu Wireframe bên dưới (`SCR-00..09`) được đồng bộ từ bản thiết kế gốc trên Google Drive.
> Ở phiên bản mã nguồn hiện tại (`12/12/2026`), hệ thống đã mở rộng thành **15 trang** (`P-113-frontend/src/pages/`), chuyển sang **4 trụ cột chấm điểm** (`Experienced` 40/30/15/15 và `OJT / Fresher` 40/5/30/25), bổ sung **Hybrid OCR**, **Batch Context**, **Email mời `.ics`** và **Admin Console tách biệt (`/admin/*`)**.
> Xem kiến trúc & giao diện hiện hành tại [SPEC_AND_DESIGN.md](SPEC_AND_DESIGN.md) và [architecture_diagram.md](architecture_diagram.md).

---

> **Căn cứ:** `01_Project_Brief_BO01.docx`, `02_PRD_v1_BO01.docx`.
> **Mức độ:** Wireframe chuẩn hóa (bố cục + thành phần + máy trạng thái + công thức + hành vi phân quyền).

---

## 1. Danh mục màn hình (Screen Inventory)

| Mã | Màn hình | Bước (Brief) | FR (PRD) | Recruiter | HR Manager |
|:--:|---|:--:|---|:--:|:--:|
| **SCR-00** | Đăng nhập | — | Phân quyền 2 vai trò | ✅ | ✅ |
| **SCR-01** | Dashboard — Danh sách đợt tuyển dụng | — | Khởi tạo đợt tuyển dụng | ✅ | ✅ |
| **SCR-02** | Tạo đợt / Chuẩn hóa JD & Trọng số | Bước 1 | FR-01.1, FR-01.2 | ✅ (trọng số chỉ xem) | ✅ (chỉnh + khóa) |
| **SCR-03** | Manager Preference Memory | Bước 1 | FR-01.3 | ❌ | ✅ |
| **SCR-04** | Upload hàng loạt, Ghép chứng từ & Tiến trình xử lý | Bước 2 | FR-02.1 → 02.4 | ✅ | ✅ |
| **SCR-05** | Bảng xếp hạng Shortlist (Blind Mode) | Bước 3–4 | FR-03.6, FR-04.1 | ✅ | ✅ |
| **SCR-06** | Chi tiết ứng viên — Đối chiếu song song + Thao tác duyệt | Bước 4 | FR-03.1→03.5, FR-04.1, FR-04.2 | ✅ (đề xuất + override) | ✅ (duyệt cuối + trả lại) |
| **SCR-07** | Hàng chờ phê duyệt (Approval Queue) | Bước 4 | FR-04.2 | ❌ | ✅ |
| **SCR-08** | Vòng 2 — Chuẩn bị phỏng vấn (Kế hoạch, Câu hỏi, Tính đãi ngộ) | Bước 4 | FR-04.3 | ✅ | ✅ |
| **SCR-09** | Audit Log & Báo cáo chống thiên vị (4 chỉ số) | Bước 4 | FR-04.4, FR-04.5 | ❌ | ✅ |

> [!NOTE]
> SCR-03 tách thành trang riêng (không nằm trong từng JD) vì PRD FR-01.3 ghi: Memory *"tự động nạp cho **mọi đợt tuyển dụng** thuộc quyền quản lý của HR Manager đó"*.

---

## 2. UI Flow tổng thể (sơ đồ điều hướng)

```mermaid
flowchart TD
    L["SCR-00 Đăng nhập"] --> D["SCR-01 Dashboard<br/>Danh sách đợt tuyển dụng"]

    D -->|"+ Tạo đợt mới"| J["SCR-02 Chuẩn hóa JD<br/>& Trọng số 3 trụ cột"]
    D -->|"Mở đợt có sẵn"| S
    D -->|"HR Manager"| M["SCR-03 Manager<br/>Preference Memory"]
    D -->|"HR Manager"| Q["SCR-07 Hàng chờ<br/>phê duyệt"]
    D -->|"HR Manager"| A["SCR-09 Audit Log &<br/>Báo cáo chống thiên vị"]

    J -->|"HR Manager khóa trọng số"| U["SCR-04 Upload hàng loạt<br/>& Ghép chứng từ (attachments_json)"]
    U -->|"Chấm xong → PENDING_REVIEW"| S["SCR-05 Bảng xếp hạng<br/>Shortlist (Blind)"]
    S -->|"Chọn 1 ứng viên"| C["SCR-06 Chi tiết ứng viên<br/>Đối chiếu song song + Duyệt"]
    Q -->|"Mở đề xuất / Trả lại"| C
    C -->|"FINAL_SHORTLISTED"| I["SCR-08 Vòng 2<br/>Chuẩn bị phỏng vấn"]
    C -.->|"Mở khóa PII / Duyệt / Sửa điểm<br/>→ ghi log"| A
```

### 2.1. Hành trình Recruiter (Maker)

```mermaid
flowchart LR
    R1["Đăng nhập"] --> R2["Tạo đợt + tải JD<br/>chọn chế độ chấm"] --> R3["Chờ HR Manager<br/>khóa trọng số"] --> R4["Upload CV + ghép<br/>chứng từ đính kèm"] --> R5["Xem Shortlist<br/>ẩn danh"] --> R6["Đối chiếu CV gốc<br/>+ evidence_quote + cờ"] --> R7{"Đề xuất"}
    R7 -->|"Propose Shortlist"| R8["Chờ HR duyệt"]
    R7 -->|"Propose Reject"| R8
    R7 -->|"Sửa điểm (override_status=PENDING)<br/>bắt buộc lý do"| R8
    R8 -->|"HR Trả lại (Return)"| R6
    R8 -->|"Được duyệt FINAL"| R9["Mở khóa PII để liên hệ<br/>+ xem bộ câu hỏi phỏng vấn"]
```

### 2.2. Hành trình HR Manager (Checker)

```mermaid
flowchart LR
    H1["Đăng nhập"] --> H2["Cấu hình Memory<br/>(một lần, dùng lại)"] --> H3["Chỉnh & khóa<br/>trọng số JD"] --> H4["Mở hàng chờ<br/>phê duyệt (SCR-07)"] --> H5["Xem đề xuất + override<br/>trên SCR-06"] --> H6{"Quyết định"}
    H6 -->|"Duyệt cuối"| H7["FINAL_SHORTLISTED<br/>→ mở Vòng 2"]
    H6 -->|"Loại cuối"| H8["FINAL_REJECTED"]
    H6 -->|"↩ Trả lại"| H9["PENDING_REVIEW<br/>(Recruiter rà soát lại)"]
    H7 --> H10["Xem Audit Log &<br/>4 chỉ số Chống thiên vị"]
```

---

## 3. Máy trạng thái hồ sơ (5 trạng thái chính + `override_status`)

Bảng `applications` giữ nguyên **5 trạng thái duyệt**; yêu cầu sửa điểm được quản lý tách biệt trong bảng `screening_results` qua `override_score`, `override_reason` và `override_status` (`NONE | PENDING | APPROVED | REJECTED`).

```mermaid
stateDiagram-v2
    [*] --> PENDING_REVIEW: AI + Code chấm xong
    PENDING_REVIEW --> PROPOSED_SHORTLIST: Recruiter đề xuất
    PENDING_REVIEW --> PROPOSED_REJECT: Recruiter đề xuất loại
    PROPOSED_SHORTLIST --> FINAL_SHORTLISTED: HR Manager duyệt
    PROPOSED_SHORTLIST --> FINAL_REJECTED: HR Manager loại
    PROPOSED_SHORTLIST --> PENDING_REVIEW: HR Manager trả lại (Return for Review)
    PROPOSED_REJECT --> FINAL_REJECTED: HR Manager xác nhận
    PROPOSED_REJECT --> PENDING_REVIEW: HR Manager trả lại (Return for Review)
    FINAL_SHORTLISTED --> [*]: Mở SCR-08 Vòng 2
    FINAL_REJECTED --> [*]
```

| Trạng thái (`applications.status`) | Nút Recruiter thấy | Nút HR Manager thấy |
|---|---|---|
| `PENDING_REVIEW` | Đề xuất Shortlist · Đề xuất Loại · Đề xuất sửa điểm | (chỉ xem — chờ Recruiter) |
| `PROPOSED_SHORTLIST` / `PROPOSED_REJECT` | (khóa — đang chờ HR) | ✅ Duyệt cuối · ❌ Loại · ↩ Trả lại (`Return for Review`) · Duyệt/Bác sửa điểm (nếu `override_status=PENDING`) |
| `FINAL_SHORTLISTED` | Mở khóa PII · Vòng 2 | Mở khóa PII · Vòng 2 |
| `FINAL_REJECTED` | (chỉ xem) | (chỉ xem) |

> [!IMPORTANT]
> Theo phần Out-of-Scope của Brief: **không có nút "Gửi email mời/loại"** ở bất kỳ màn hình nào. Sau khi mở khóa PII, giao diện chỉ hiển thị thông tin liên hệ để HR tự liên hệ.

---

## 4. Wireframe từng màn hình

### Khung chung (App Shell)

```text
+--------------------------------------------------------------------------------+
| [Logo] AI Screening Agent      Đợt: AI Engineer 11/2026 ▾     👤 Lan (Recruiter)▾|
+-----------+--------------------------------------------------------------------+
| SIDEBAR   |                                                                    |
| ▸ Dashboard          |                    NỘI DUNG MÀN HÌNH                    |
| ▸ Đợt tuyển dụng     |                                                         |
| ▸ Hàng chờ duyệt 🔴3 |   (mục chỉ HR Manager mới thấy: Hàng chờ, Memory, Audit)|
| ▸ Manager Memory     |                                                         |
| ▸ Audit Log          |                                                         |
+-----------+--------------------------------------------------------------------+
```

### SCR-00 — Đăng nhập

```text
+--------------------------------------+
|        AI Screening Agent            |
|   Email    [______________________]  |
|   Mật khẩu [______________________]  |
|            [      Đăng nhập      ]   |
|   (Tài khoản demo: recruiter / hr)   |
+--------------------------------------+
```
Sau khi đăng nhập, hệ thống chuyển tới SCR-01 và hiện menu theo `role`.

### SCR-01 — Dashboard / Danh sách đợt tuyển dụng

```text
+--------------------------------------------------------------------------------+
| Đợt tuyển dụng                                          [+ Tạo đợt tuyển dụng] |
| [Tổng CV: 412] [Chờ sơ duyệt: 58] [Chờ HR duyệt: 12] [Đã vào Shortlist: 21]     |
|--------------------------------------------------------------------------------|
| Tên đợt              | Chế độ             | Trọng số   | CV  | Trạng thái | ⋯   |
| AI Engineer 11/2026  | EXPERIENCED_HIRE   | 🔒 Đã khóa  | 124 | Đang duyệt | Mở  |
| Thực chiến AI K3     | OJT_TALENT_PROGRAM | ⚠ Chưa khóa | 0   | Nháp       | Mở  |
+--------------------------------------------------------------------------------+
```

### SCR-02 — Chuẩn hóa JD & Trọng số (FR-01.1, FR-01.2)

```text
+------------------------------------------+-------------------------------------+
| ① TẢI JD                                 | ③ TRỌNG SỐ 3 TRỤ CỘT                |
| [Tải PDF/DOCX] hoặc [Dán văn bản ______] | Chế độ: (•) EXPERIENCED_HIRE        |
| [Chuẩn hóa bằng RAG ESCO/O*NET]          |         ( ) OJT_TALENT_PROGRAM      |
|------------------------------------------| Kỹ năng       [=====O----]  45%     |
| ② KẾT QUẢ CHUẨN HÓA (sửa được)           | Kinh nghiệm   [====O-----]  35%     |
| Must-have:  [Python ×] [FastAPI ×] [+]   | Học vấn/CC    [==O-------]  20%     |
| Nice-to-have: [Docker ×] [OCR ×] [+]     | Tổng: 100% (1.00) ✔                 |
| KN tối thiểu: [18] tháng                 |                                     |
| GPA tối thiểu: [2.8]/4.0                 | Recruiter: thanh trượt bị khóa      |
| Chứng chỉ: [IELTS ≥ 6.5]                 | HR Manager: [🔒 Khóa trọng số]      |
+------------------------------------------+-------------------------------------+
|                         [Lưu nháp]  [Tiếp: Upload hồ sơ →] (mờ nếu chưa khóa)  |
+--------------------------------------------------------------------------------+
```
- Chế độ OJT gợi ý mặc định: Kỹ năng & Đồ án **50%** – Học vấn & GPA **35%** – Kinh nghiệm **15%** (đúng PRD FR-01.2).
- Nút **Tiếp** chỉ bấm được khi tổng trọng số = 100% **và** trọng số đã được HR Manager khóa.

### SCR-03 — Manager Preference Memory (FR-01.3, chỉ HR Manager)

```text
+--------------------------------------------------------------------------------+
| Tiêu chí ưu tiên của phòng ban (áp dụng cho mọi đợt tuyển của tôi)             |
| [Nhập tiêu chí, VD: "Ưu tiên đồ án AI có GitHub rõ ràng" ______] [+ Thêm]       |
|--------------------------------------------------------------------------------|
| ● Ưu tiên kinh nghiệm sản phẩm thực tế chịu tải cao     [Bật ✓] [Sửa] [Xóa]    |
| ● Ưu tiên sinh viên có giải NCKH                        [Tắt  ] [Sửa] [Xóa]    |
+--------------------------------------------------------------------------------+
```

### SCR-04 — Upload hàng loạt, Ghép chứng từ & Tiến trình (FR-02.1 → 02.4)

```text
+--------------------------------------------------------------------------------+
| +----------------------------------------------------------------------------+ |
| |  ⬆ Kéo thả 10–200 file: CV (PDF / scan / PNG / JPG) + bảng điểm, chứng chỉ | |
| +----------------------------------------------------------------------------+ |
| Ghép chứng từ (attachments_json):                                              |
| (•) Tự động gom nhóm theo tiền tố tên file (<MaUngVien>_CV / _BangDiem)        |
| ( ) Đối khớp tên ứng viên ở tiền xử lý PII   ( ) Kéo thả ghép thủ công         |
|--------------------------------------------------------------------------------|
| Tiến độ lô: [██████████████░░░░░░] 72/100       Cache hit: 18 · Lỗi: 2        |
|--------------------------------------------------------------------------------|
| Mã / File          | Đính kèm đã ghép       | Đọc/OCR | Trùng lặp | Ẩn PII | Cờ |
| CAND-001_CV.pdf    | + BangDiem.pdf, IELTS  | ✔ PDF   | ✔         | ✔      |    |
| CAND-002_CV.jpg    | + TOEIC.jpg            | ✔ OCR   | ✔         | ✔      | ⚠  |
| CAND-003_CV.pdf    | [Kéo thả ghép chứng từ]| ✔ PDF   | ♻ SHA-256 | —      |DUP |
+--------------------------------------------------------------------------------+
|                                            [Xem bảng xếp hạng →]               |
+--------------------------------------------------------------------------------+
```

### SCR-05 — Bảng xếp hạng Shortlist, chế độ ẩn danh (FR-03.6, FR-04.1)

```text
+--------------------------------------------------------------------------------+
| Công thức: Total = round(W_skill·S_skill + W_exp·S_exp + W_edu·S_edu, 2)       |
| Lọc: [Trạng thái ▾] [Cờ cảnh báo ▾] [Điểm ≥ __]   🔍 Tìm mã    [⬇ Xuất CSV]   |
|--------------------------------------------------------------------------------|
| # | Mã       | Điểm gốc | KN/KN/HV   | Tháng KN thực | GPA 4.0 | Cờ     | TT  |
| 1 | CAND-001 | 89.50    | 92/86/90   | 18 (khai 30)  | 3.44    | 🔵OVLP | 🟢FIN|
| 2 | CAND-002 | 81.00    | 86/74/82   | 20            | 3.52    | 🟡EXP  | 🔵PRO|
| 3 | CAND-003 | 58.50 ⏳ | 65/55/48   | 14 (khai 24)  | 2.85    | 🔴MIS  | 🔵PRO|
|   |          | (Chờ sửa)|            |               |         |        |     |
| 4 | CAND-004 | 42.00    | 45/40/38   | 9             | N/A     | 🟡MISS | 🟡PEN|
+--------------------------------------------------------------------------------+
```
- **Chú thích:** Chứng chỉ bị gắn cờ `EXPIRED_CERTIFICATE` hoặc `EVIDENCE_MISMATCH` không được cộng điểm chứng chỉ vào $S_{\text{edu}}$.
- Khi `override_status = PENDING`, cột điểm hiển thị **điểm gốc** kèm nhãn **`⏳ Chờ duyệt sửa điểm`**.

### SCR-06 — Chi tiết ứng viên: đối chiếu song song + duyệt (FR-03.x, FR-04.1, FR-04.2)

```text
+---------------------------------------+----------------------------------------+
| TRÁI: TÀI LIỆU GỐC                    | PHẢI: GIẢI THÍCH (XAI)                 |
| [CV tr.1] [CV tr.2] [Bảng điểm] [IELTS]| CAND-001 · 89.50đ · PROPOSED_SHORTLIST |
| +-----------------------------------+ | Kỹ năng 92 · Kinh nghiệm 86 · HV 90     |
| | (Trình xem PDF/ảnh)               | |----------------------------------------|
| | Họ tên: ███████ (đã ẩn)            | | 📌 Trích dẫn (FR-03.1)                 |
| | ...                               | | • LangGraph — tr.1 — khớp 98% [→ xem]  |
| | [vùng tô vàng = evidence_quote    | |   "Built a multi-node LangGraph..."    |
| |  đang được chọn bên phải]         | | 🧮 Kinh nghiệm (FR-03.3)               |
| |                                   | |   [timeline: ███ TechNova ]            |
| +-----------------------------------+ |   [           ██ Upwork (trùng→gộp)]   |
| 🔒 PII đang ẩn [Mở khóa PII]*         |   Thực tế 18 tháng · Gap: không có     |
|                                       | 🎓 GPA & Chứng chỉ (FR-03.4, 03.5)     |
|                                       |   8.6/10 → 3.44/4.0 · IELTS 7.5 còn hạn |
|                                       |   Đối soát bảng điểm: ✔ khớp           |
|                                       |----------------------------------------|
|                                       | ⚖ THAO TÁC (đổi theo vai trò + TT)     |
|                                       | Recruiter: [Đề xuất SL] [Đề xuất loại] |
|                                       |   Sửa điểm: [__] Lý do*: [________]    |
|                                       | HR Mgr:   [✅ Duyệt] [❌ Loại]          |
|                                       |   [↩ Trả lại (Return for Review)]      |
|                                       |   (Nếu override PENDING: [Duyệt][Bác]) |
+---------------------------------------+----------------------------------------+
```
\* **Mở khóa PII** chỉ bấm được khi hồ sơ đã ở `FINAL_SHORTLISTED`. Trước khi mở sẽ hiện hộp xác nhận "Thao tác này được ghi vào Audit Log".

### SCR-07 — Hàng chờ phê duyệt (chỉ HR Manager)

```text
+--------------------------------------------------------------------------------+
| Hàng chờ phê duyệt (12)        Lọc: [Loại đề xuất ▾] [Đợt ▾]   [Duyệt hàng loạt]|
|--------------------------------------------------------------------------------|
| ☐ | Mã       | Trạng thái / Đề xuất | Người đề xuất | Điểm AI → Sửa   | Thao tác|
| ☐ | CAND-002 | PROPOSED_SHORTLIST   | Lan           | 81.00           | [Mở] [↩]|
| ☐ | CAND-003 | PROPOSED_SHORTLIST   | Lan           | 58.50 → 68.00 ⏳| [Mở] [↩]|
| ☐ | CAND-004 | PROPOSED_REJECT      | Minh          | 42.00           | [Mở] [↩]|
+--------------------------------------------------------------------------------+
  Bấm [Mở] để mở SCR-06 hoặc bấm [↩ Trả lại] (Return for Review → PENDING_REVIEW)
```

### SCR-08 — Vòng 2: Chuẩn bị phỏng vấn (FR-04.3, chỉ khi `FINAL_SHORTLISTED`)

```text
+------------------------------------------+-------------------------------------+
| Ứng viên: [CAND-001 ▾]  [↻ Sinh lại]     | 💰 TÍNH ĐÃI NGỘ (100% code)          |
|------------------------------------------| Gross: [32,000,000]  Người PT: [0]  |
| 📋 Kế hoạch phỏng vấn (45')              | BH bắt buộc (10.5%)   -3,360,000    |
|  00–10' Kiểm chứng LangGraph             | Giảm trừ gia cảnh     11,000,000    |
|  10–25' Docker/CI-CD (chưa có trích dẫn) | Thu nhập tính thuế    17,640,000    |
|  25–35' Làm rõ giai đoạn làm song song   | Thuế TNCN lũy tiến    -1,896,000    |
|  35–45' Thăm dò kỳ vọng đãi ngộ          | NET                   26,744,000    |
| 🎯 Câu hỏi cá nhân hóa (5–8)             | Ngân sách 35tr: ✔ trong ngân sách   |
|  1. [Kỹ năng mỏng] ...        [Sửa][Xóa] |                                     |
|  2. [Gap / lệch chứng từ] ... [Sửa][Xóa] |                                     |
|  3. [Đãi ngộ] ...             [Sửa][Xóa] |  [⬇ Xuất PDF cho người phỏng vấn]   |
+------------------------------------------+-------------------------------------+
```

### SCR-09 — Audit Log & Báo cáo chống thiên vị (FR-04.4, FR-04.5, chỉ HR Manager)

```text
+--------------------------------------------------------------------------------+
| [Tab: Audit Log]  [Tab: Báo cáo chống thiên vị (4 chỉ số)]      [⬇ Xuất CSV]   |
|--------------------------------------------------------------------------------|
| (Tab 1 - Audit Log) Lọc: [Hành động ▾] [Người dùng ▾] [Từ ngày – Đến ngày]     |
| Thời gian   | Người    | Hành động        | Đối tượng | Trước → Sau | Lý do   |
| 15/11 20:40 | HR Hương | FINAL_SHORTLISTED| CAND-001  | —           | —       |
| 15/11 20:38 | Lan      | OVERRIDE_PENDING | CAND-003  | 58.5 → 68.0 | "..."   |
| 15/11 20:37 | HR Hương | RETURN_FOR_REVIEW| CAND-004  | PROPOSED→PEN| "Check.."|
| 15/11 20:35 | Lan      | PII_UNMASK       | CAND-001  | —           | —       |
|--------------------------------------------------------------------------------|
| (Tab 2 - Báo cáo chống thiên vị: 4 chỉ số định lượng đã chốt)                  |
| 1. Tuân thủ Blind Screening trước khi mở PII:     100% (0 mở PII trước duyệt)  |
| 2. Tỷ lệ & biên độ sửa điểm (Δ) theo Recruiter:   Lan: 8.1% (Δ +6.5đ)          |
| 3. Lượt mở khóa PII theo trạng thái hồ sơ:        FINAL_SHORTLISTED: 21 · Khác: 0|
| 4. Phân bổ Duyệt/Loại theo dải điểm AI:           [80-100]: 95% · [60-79]: 35% |
+--------------------------------------------------------------------------------+
```

---

## 5. Quy ước giao diện chung

| Thành phần | Quy ước |
|---|---|
| **Màu huy hiệu** | 🟢 Đạt / đã duyệt · 🔵 Code đã xử lý (gộp trùng) / đã đề xuất · 🟡 Cần kiểm tra (hết hạn, gap, thiếu dữ liệu, chờ duyệt sửa điểm) · 🔴 Sai lệch / trùng lặp / bị loại · 🟣 Chạm giới hạn Token |
| **Ẩn danh** | Mặc định hiện `CAND-XXXX` ở mọi màn hình; tên thật chỉ hiện sau khi mở khóa PII |
| **Phân quyền** | Thành phần không có quyền: **ẩn hẳn** (menu) hoặc **khóa + tooltip lý do** (thanh trượt, nút duyệt) |
| **Xác nhận** | Mọi thao tác ghi Audit Log (mở PII, khóa trọng số, trả lại, phê duyệt cuối) đều có hộp xác nhận |
| **Responsive** | ≥ 1024px: SCR-06 chia 2 cột 6/6 · < 1024px: xếp dọc, thêm tab "Tài liệu / Giải thích" |
| **Dark/Light mode** | Dùng biến màu theme của Shadcn/UI (`bg-background`, `text-foreground`, `border-border`) |

---

## 6. Quyết định thiết kế & Đồng bộ hóa với PRD (Đã chốt)

1. **Cơ chế `DRAFT_OVERRIDE` (`FR-04.2` & Mục 5 PRD):** Giữ nguyên 5 trạng thái luồng duyệt trong bảng `applications` (`PENDING_REVIEW`, `PROPOSED_SHORTLIST`, `PROPOSED_REJECT`, `FINAL_SHORTLISTED`, `FINAL_REJECTED`). Quản lý sửa điểm qua `override_score`, `override_reason`, `override_status` (`NONE | PENDING | APPROVED | REJECTED`) trong `screening_results`. Khi chờ duyệt (`PENDING`), SCR-05 hiển thị **điểm gốc** kèm nhãn `⏳ Chờ duyệt sửa điểm`.
2. **Báo cáo chống thiên vị (SCR-09 & `FR-04.5`):** Chốt **4 chỉ số định lượng**: (1) Tỷ lệ tuân thủ Blind Screening trước khi mở PII, (2) Tỷ lệ & biên độ sửa điểm ($\Delta$) theo từng Recruiter, (3) Thống kê lượt mở khóa PII theo trạng thái hồ sơ, (4) Phân bổ quyết định Duyệt/Loại theo dải điểm AI.
3. **Ghép chứng từ đính kèm khi Batch Upload (SCR-04 & `FR-02.1`):** Tự động gom nhóm theo tiền tố tên file (`<MaUngVien>_CV.pdf`, `<MaUngVien>_BangDiem.pdf`), tự động đối khớp tên ứng viên ở bước tiền xử lý PII, và cho phép kéo thả ghép thủ công trên SCR-04; lưu vào `applications.attachments_json` (`JSONB`) kèm `file_sha256` từng file.
4. **Hành động "Trả lại" (`PROPOSED_* → PENDING_REVIEW`):** Bổ sung chính thức nút **↩ Trả lại (`Return for Review`)** cho HR Manager ở SCR-06 / SCR-07 đối với cả `PROPOSED_SHORTLIST` và `PROPOSED_REJECT`.
5. **Công thức tính Điểm tổng hợp (`FR-03.6`):** $\text{Total Score} = \text{round}(W_{\text{skill}} \cdot S_{\text{skill}} + W_{\text{exp}} \cdot S_{\text{exp}} + W_{\text{edu}} \cdot S_{\text{edu}}, 2)$ với $W_{\text{skill}} + W_{\text{exp}} + W_{\text{edu}} = 1.00$; chứng chỉ gắn cờ `EXPIRED_CERTIFICATE` hoặc `EVIDENCE_MISMATCH` không được cộng điểm chứng chỉ vào $S_{\text{edu}}$.
