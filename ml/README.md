# Thư mục ml

## Bố cục dữ liệu
```
data/
  ids/raw/         CSV gốc CIC-IDS2017 (tự tải, 8 file MachineLearningCVE)
  ids/processed/   do preprocess.py tạo
  email/kaggle/    6 file CSV nguồn email: ceas_08, enron, ling, spamassasin, nazario, nigerian_fraud
  email/external/  (tùy chọn) bộ email ngoài để chạy eval_external_email.py
models/            mô hình đã huấn luyện (không kèm trong gói)
results/           báo cáo đánh giá (multiclass_report.json, email_eval.json, threshold_analysis.json, ...)
```

## Thứ tự chạy
1. `python preprocess.py` (cần CSV trong `data/ids/raw`; xóa `data/ids/processed` cũ trước khi chạy lại)
2. `python train_multiclass.py` (15 nhãn; thêm `--sample 0.1 --trees 30` để chạy thử nhanh)
3. `python train_email.py` (đọc `data/email/kaggle`; thêm `--skip-eval` để chỉ huấn luyện, bỏ bước đánh giá)
4. `uvicorn serve:app --port 8001` (khởi động lại sau mỗi lần huấn luyện)
5. `python make_network_samples.py` (tùy chọn: tạo file mẫu để thử upload; chạy lại sau mỗi lần huấn luyện hoặc đổi quy tắc)

## Các script phân tích (tùy chọn, không ảnh hưởng dịch vụ đang chạy)
- `python threshold_analysis.py`: so sánh quy tắc A và B ở các ngưỡng 0,5 đến 0,95 (cảnh báo giả trên 1.000 luồng BENIGN, tỉ lệ tấn công có cảnh báo, recall/precision các lớp Bot, web attack, PortScan, DDoS) và bảng hiệu chỉnh của Random Forest. Thêm `--sample 0.2` để chạy thử nhanh. Ghi `results/threshold_analysis.json`.
- `python eval_external_email.py --csv <file> --subject-col ... --body-col ... --label-col ... --spam-values ...`: đo mô hình email hiện tại trên bộ dữ liệu ngoài (ví dụ để đo phishing mới hoặc thư do LLM viết). Đọc giấy phép bộ dữ liệu trước khi dùng. Ghi `results/email_external_eval.json`.
- `python train_gb_compare.py`: huấn luyện Gradient Boosting trên cùng dữ liệu và so sánh với Random Forest. Không ghi đè `rf_multiclass.pkl`. Thêm `--sample 0.1 --iters 100` để thử nhanh.

## Ghi chú
- `preprocess.py` loại dòng trùng trước khi chia train/test và chỉ fit scaler trên tập train.
- `serve.py` dừng nếu thiếu `rf_multiclass.pkl`, `network_labels.json`, `scaler.pkl` hoặc `feature_cols.pkl`. Thiếu `email_svm.pkl` thì nguồn email trả 503.
- Phiên bản mô hình là 8 ký tự đầu SHA-256 của file `.pkl`, nên huấn luyện lại thì phiên bản đổi.
- **Quy tắc sinh cảnh báo luồng mạng (quy tắc B, đang dùng):** `serve.py` tính P(tấn công) = 1 − P(BENIGN). Nếu P(tấn công) ≥ 0,5 thì nhãn là lớp tấn công có xác suất cao nhất và `confidence` = P(tấn công); ngược lại nhãn là BENIGN và `confidence` = P(BENIGN). Backend sinh cảnh báo khi nhãn thuộc lớp nguy hiểm và `confidence` ≥ ngưỡng. Hệ quả: ngưỡng nhỏ hơn 0,5 hoạt động như 0,5 với luồng mạng. Quy tắc A cũ (xác suất của lớp argmax) bỏ sót tấn công web vì xác suất bị chia giữa các lớp giống nhau; so sánh chi tiết ở `SYSTEM_DESIGN.md` mục 8.1 và tái tạo bằng `threshold_analysis.py`.
- Email không đổi: `confidence` = max(p, 1 − p) với p là xác suất spam.