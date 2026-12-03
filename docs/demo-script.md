# Kịch bản video demo 3 phút — Vietnamese Invoice & Expense Agent

> **Ngôn ngữ**: Tiếng Việt (phụ đề tiếng Anh khi dựng video).  
> **Chế độ chạy khuyến nghị khi quay**: `LLM_MODE=replay` (không phụ thuộc quota/rate limit của nhà cung cấp LLM).  
> **Lưu ý**: File này giao phần kịch bản, dữ liệu nền và câu lệnh; việc quay màn hình và thu âm là do bạn tự thực hiện trên máy của mình.

---

## Chuẩn bị trước khi bấm máy

Mở terminal ở thư mục gốc của repo và chạy lần lượt:

```bash
# 1. Dựng Postgres 17 + pgvector, chạy migration và seed dữ liệu tham chiếu
make dev

# 2. Sinh corpus 300 hóa đơn synthetic (seed 42)
make generate

# 3. Nạp sẵn một lô thực tế có ca vượt ngân sách MKT tháng 2026-07 (và mở hàng chờ duyệt)
LLM_MODE=replay .venv/bin/python -m scripts.load_gate_overspend

# 4. Khởi động đồng thời FastAPI (port 8000) và Streamlit UI (port 8501)
LLM_MODE=replay make demo
```

Mở sẵn trên trình duyệt:
- Tab 1: `http://127.0.0.1:8501` (giao diện Streamlit tiếng Việt).
- Tab 2 (hoặc cửa sổ editor): `tests/fixtures/real_samples/phongvu_gtgt_tdiep_2.0.0.xml` và `docs/eval-report.md`.
- Một cửa sổ terminal thứ hai đặt cạnh trình duyệt để quay cảnh `kill -9` ở phút 2:00.

---

## Danh sách cảnh quay (Shot list — 3:00)

| Timecode | Cảnh quay | Mục tiêu cần người xem nhớ |
|---|---|---|
| `0:00–0:25` | Bài toán & 1 hóa đơn XML thật trên màn hình | QĐ-1450 XML thực tế khác xa giả định; parser viết từ file thật |
| `0:25–1:10` | Upload qua UI → `enrichment_graph` → cờ bật deterministic | 5/8 node không gọi LLM; LLM không bao giờ bật cờ |
| `1:10–2:00` | Ca vượt ngân sách → hàng chờ duyệt → duyệt → ghi bút toán | Đối chiếu ngân sách tuần tự + guard 3 lớp trước khi hạch toán |
| `2:00–2:35` | **Money shot**: `kill -9` khi đang treo `interrupt()` → khởi động lại → resume hoàn tất | HITL bền qua biên process nhờ PostgresSaver |
| `2:35–3:00` | Bảng `docs/eval-report.md` (gồm cả 2 điểm trượt & 1 pending) | Báo cáo trung thực, đo trước tối ưu sau |

---

### Cảnh 1 (`0:00–0:25`) — Bài toán và một hóa đơn XML thật

- **Hành động trên màn hình**:
  - Mở `tests/fixtures/real_samples/phongvu_gtgt_tdiep_2.0.0.xml` (cuộn nhanh qua `<TDiep>`, `<HDon>`, `<TTKhac>`, `<DSCKS>`).
  - Mở nhanh `tests/fixtures/real_samples/hokinhdoanh_banhang_qrcode_2.1.0.xml` để chỉ ra hóa đơn bán hàng không VAT và dòng ghi chú `TChat=4`.
- **Lời thoại gợi ý**:
  > *"Đây là hai hóa đơn điện tử Việt Nam thật đã ẩn danh theo chuẩn QĐ-1450. Một tờ có vỏ bọc `TDiep`, tờ kia root là `HDon` thẳng; có tờ có dòng ghi chú `TChat=4` không mang tiền, có tờ tiền hàng nằm trong `TTKhac`. Nếu để LLM đọc thô rồi tự quyết định ghi sổ kế toán thì rủi ro sai số học và prompt injection rất cao. Dự án này tách rạch ròi: cái gì deterministic thì Python và Postgres làm chính xác; LLM chỉ làm phân loại, kiểm toán và fallback Vision khi thiếu XML."*

---

### Cảnh 2 (`0:25–1:10`) — Upload → `enrichment_graph` → Cờ bật deterministic

- **Hành động trên màn hình**:
  - Chuyển sang Streamlit (`http://127.0.0.1:8501`), trang **"Tải lên hóa đơn"**.
  - Chọn một vài hóa đơn từ `corpus/` (ví dụ `INV-0001.xml`, `INV-0002.xml`, `INV-0003.xml`, hoặc một file có lỗi số học như `INV-0041.xml`), chọn phòng ban `MKT`, bấm **"Xử lý"**.
  - Chờ thanh trạng thái cập nhật tiến độ lô (`đã lưu ... · đã hạch toán ...`).
  - Mở trang **"Hàng chờ duyệt"** hoặc **"Chi tiết & quyết định"** để chỉ vào danh sách cờ (`ARITHMETIC_MISMATCH` / `BUDGET_BREACH`).
- **Lời thoại gợi ý**:
  > *"Khi upload một lô hóa đơn, `batch_graph` fan-out từng hóa đơn vào `enrichment_graph`. Trong 8 node của graph này, 5 node hoàn toàn không gọi LLM. Mọi cờ cảnh báo đều do Python deterministic tính từ XML và dữ liệu trong Postgres; response model của LLM khóa `extra='forbid'` và không chứa bất kỳ field duyệt, cờ hay trạng thái nào — tức là bản thân structured output là ranh giới an ninh."*

---

### Cảnh 3 (`1:10–2:00`) — Vượt ngân sách → Hàng chờ duyệt → Người duyệt → Ghi bút toán

- **Hành động trên màn hình**:
  - Tại trang **"Hàng chờ duyệt"**, chọn hóa đơn vượt ngân sách của phòng `MKT` (chuỗi chuẩn `35.000.000 → 15.000.000 → -5.000.000`, `INV-0001` hoặc hóa đơn `MKT` đang chờ từ bước chuẩn bị).
  - Vào **"Chi tiết & quyết định"**: chỉ nhanh phần gợi ý phân loại TT133, các cờ cảnh báo, rồi nhập lý do và bấm **"Duyệt"**.
  - Chuyển sang trang **"Báo cáo"** để thấy biểu đồ ngân sách, cờ cảnh báo, tỷ lệ duyệt và phần nhận xét tiếng Việt của kỳ hiện tại.
- **Lời thoại gợi ý**:
  > *"Sau khi fan-out chạy xong, `serial_join` gom toàn bộ lô vào một transaction duy nhất và trừ ngân sách tuần tự theo thứ tự chuẩn hóa `(ngày phát hành, ký hiệu, số hóa đơn)` — xáo trộn thứ tự upload 10 lần vẫn luôn ra đúng một hóa đơn vượt ngân sách. Hóa đơn bị gắn cờ tự động mở một `approval_graph` và dừng ở `interrupt()`, không hề chặn phần còn lại của lô. Khi kế toán bấm duyệt, `create_journal_entry` không tin graph state mà đọc lại bảng `approvals` từ Postgres, qua CHECK constraint cân đối Nợ/Có và bảng `audit_log` đã `REVOKE UPDATE, DELETE` rồi mới hạch toán."*

---

### Cảnh 4 (`2:00–2:35`) — Money shot: `kill -9` giữa lúc treo `interrupt()`, khởi động lại và resume

- **Hành động trên màn hình**:
  1. Ở trang **"Hàng chờ duyệt"**, chỉ ra vẫn còn một hóa đơn đang ở trạng thái chờ duyệt (`decision IS NULL`).
  2. Quay sang cửa sổ terminal đang chạy `make demo` (hoặc tìm PID của `uvicorn` / `streamlit`) và gõ lệnh giết process đột ngột:
     ```bash
     pkill -9 -f "uvicorn invoice_agent.api.app"
     ```
  3. Chạy `recover_pending.py` để chứng minh danh sách thread chờ vẫn được khôi phục từ Postgres và `PostgresSaver` vẫn giữ nguyên `__interrupt__`:
     ```bash
     .venv/bin/python -m scripts.recover_pending
     ```
  4. Khởi động lại API (hoặc `LLM_MODE=replay make demo`), quay lại Streamlit, mở lại đúng hóa đơn đang chờ đó và bấm **"Duyệt"** — bút toán vẫn post thành công.
- **Lời thoại gợi ý**:
  > *"Điểm phân biệt HITL thật với một hộp thoại confirm giả nằm ở đây: hóa đơn đang dừng ở `interrupt()`, toàn bộ checkpoint đã nằm trong schema `langgraph` của Postgres. Bây giờ tôi `kill -9` sập hẳn server API. Khởi động lại từ con số không, `recover_pending.py` quét `approvals WHERE decision IS NULL` và xác nhận interrupt vẫn còn sống. Trên UI, người duyệt mở lại đúng hóa đơn lúc nãy, bấm duyệt và bút toán vẫn ghi xong đúng một lần."*

---

### Cảnh 5 (`2:35–3:00`) — Bảng eval trung thực (`docs/eval-report.md`)

- **Hành động trên màn hình**:
  - Mở `docs/eval-report.md` (hoặc phần **Results** ở `README.md`).
  - Lướt nhanh qua các dòng đạt (`Classification 95.4% vs keywords_vi 57.9%`, `XML extraction 1.000`, `HITL durability 10/10`, `Cost $0.000`) và dừng lại 5 giây ở hai dòng trượt (`Security 22/24 negative control`, `Auditor 0.000 (95% CI 0.000–0.243, n=12)`) cùng dòng `Business / STP pending`.
- **Lời thoại gợi ý**:
  > *"Cuối cùng là bảng đo lường trong `docs/eval-report.md`, nơi mọi con số trong README đều được kiểm tra tự động để không lệch với báo cáo. Classification đạt 95,4% so với baseline 57,9%; XML và validation 0% false positive; HITL sống sót 10/10 sau `kill -9`. Và dự án công bố thẳng các điểm không đạt: negative control injection trượt 2/24 nhưng bị chặn bởi cờ ngân sách, còn Auditor phản biện chỉ đạt 0.000 trên 12 mẫu — đủ bằng chứng thực nghiệm để không thêm LLM Supervisor."*
