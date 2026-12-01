# Cơ sở dữ liệu (phiên bản incident-first)

Luồng: tạo sự cố, upload file luồng mạng/email vào sự cố, mô hình phân loại từng dòng, dòng vượt ngưỡng và thuộc lớp nguy hiểm sinh cảnh báo gắn vào sự cố, chuyên viên xác minh.

## Các bảng

| Bảng | Vai trò | Ghi chú |
|---|---|---|
| `users` | Tài khoản chuyên viên | Một vai trò (`analyst`), không khóa tài khoản sau đăng nhập sai |
| `attack_types` | Danh mục loại tấn công của **sự cố** | Người dùng chọn trên form; hệ thống gợi ý dựa trên nhãn chiếm đa số của cảnh báo (bảng ánh xạ ở `app/core/constants.py`) |
| `incidents` | Sự cố | `code` duy nhất dạng `INC-2026-0001`; trạng thái `new, in_progress, resolved, closed, cancelled` |
| `incident_status_history` | Lịch sử chuyển trạng thái | Cột `note` là lý do (bắt buộc khi hủy hoặc mở lại) **hoặc kết luận xử lý** (bắt buộc, tối thiểu 10 ký tự, khi chuyển sang `resolved`). Là nguồn tính MTTA |
| `uploads` | File đã upload | Hash SHA-256, số dòng, tiến độ, trạng thái, phiên bản mô hình, ngưỡng và lớp nguy hiểm đã áp dụng, phân bố nhãn, confidence trung bình |
| `alerts` | Cảnh báo | `incident_id` cho phép rỗng (đã gỡ khỏi sự cố); `UNIQUE(upload_id,row_index)`; `row_data` giữ nội dung dòng gốc |
| `alert_move_history` | Lịch sử gỡ/chuyển cảnh báo | `to_incident_id` rỗng nghĩa là gỡ |
| `labels` | Nhãn **đầu ra của mô hình**, kèm `is_dangerous` | Khác với `attack_types`; nhãn mới từ dịch vụ AI tự được thêm |
| `models` | Mô hình đang dùng | Đồng bộ từ dịch vụ AI (`POST /models/sync`); lưu cả danh sách cột đầu vào |
| `settings` | Cấu hình | `threshold_network`, `threshold_email`, `max_upload_mb`, `max_rows`, `batch_size` |

Các thay đổi nghiệp vụ gần đây (kết luận xử lý, chặn đóng sự cố khi còn cảnh báo chưa xác minh, MTTA/MTTR, gợi ý loại tấn công, tỉ lệ cảnh báo giả theo nhãn) **không đổi cấu trúc bảng**, nên không cần database mới.

## Quy ước

- `alerts.row_index`: số thứ tự dòng dữ liệu trong file gốc, tính từ 1 (không tính dòng tiêu đề; với file CSV, dòng trong trình soạn thảo là `row_index + 1`; với JSON là vị trí trong mảng; với ZIP email là thứ tự tên file trong ZIP).
- `confidence`: xác suất gắn với nhãn được dự đoán (0 đến 1). Cảnh báo chỉ sinh khi nhãn nguy hiểm **và** `confidence >= ngưỡng`. Ý nghĩa cụ thể theo nguồn:
  - **Luồng mạng** (quy tắc B): nếu P(tấn công) = 1 − P(BENIGN) ≥ 0,5 thì nhãn là lớp tấn công có xác suất cao nhất và `confidence` = P(tấn công); ngược lại nhãn là BENIGN và `confidence` = P(BENIGN). Ngưỡng nhỏ hơn 0,5 hoạt động như 0,5.
  - **Email**: `confidence` = max(p, 1 − p) với p là xác suất spam.
- Sinh cảnh báo nguyên tử: kết quả của các lô được gom trong bộ nhớ, chỉ ghi vào `alerts` bằng một giao dịch khi cả file xử lý xong. File lỗi để lại `uploads.status = failed` và không có cảnh báo nào.
- Chống trùng: cùng `file_hash` (SHA-256 nội dung file) với một upload không lỗi **trong cùng sự cố** thì bị chặn (409). Cùng file ở **sự cố khác** vẫn được nhận nhưng kèm cảnh báo ("File giống hệt file đã upload ở sự cố ..."), vì một file có thể liên quan nhiều sự cố. Các trạng thái `pending`, `processing`, `completed` đều tính là trùng; `failed` không tính nên upload lại được. Ràng buộc này do ứng dụng kiểm tra, không có `UNIQUE` trong cơ sở dữ liệu (vì file `failed` được phép trùng và vì khác sự cố được phép trùng); chỉ mục `ix_uploads_incident_hash(incident_id, file_hash)` phục vụ việc kiểm tra.
- Không đóng được sự cố (`closed`) khi còn cảnh báo `unverified` thuộc sự cố đó (409). Đánh dấu `resolved` vẫn được, kèm cảnh báo trên giao diện.
- MTTA = từ `incidents.created_at` đến lần đầu có dòng `new_status = in_progress` trong `incident_status_history`. MTTR = từ `created_at` đến `resolved_at`, chỉ tính sự cố đang ở `resolved` hoặc `closed` (mở lại rồi xử lý lại thì `resolved_at` là lần cuối).
- Tỉ lệ cảnh báo giả = `dismissed / (verified + dismissed)`, tính toàn hệ thống và theo từng `predicted_label`. Không phải false positive rate chuẩn FP/(FP+TN) vì dòng BENIGN không được lưu.
- Xóa sự cố chỉ khi không có cảnh báo nào thuộc về nó hoặc truy vết về file của nó; nếu không thì dùng Hủy/Đóng.
- Thời gian lưu theo UTC, không kèm múi giờ.
- `schema_mssql.sql` sinh từ model, chỉ để tham khảo; ứng dụng tự tạo bảng khi khởi động. Dùng **một database mới** (ví dụ `thesis_incident_v2`), vì tên các bảng `users`, `incidents`, `alerts` trùng bản cũ nhưng khác cấu trúc.