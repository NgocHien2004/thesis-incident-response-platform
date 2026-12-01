"""So sánh Gradient Boosting với Random Forest trên cùng tập huấn luyện/kiểm thử đã loại trùng.

Đề bài gợi ý Gradient Boosting làm mô hình chính; hệ thống đang dùng Random Forest. Script này huấn luyện
HistGradientBoostingClassifier trên đúng dữ liệu của train_multiclass.py và ghi số liệu cùng định dạng để so sánh
(macro F1, recall/precision từng lớp). KHÔNG ghi đè models/rf_multiclass.pkl; chỉ lưu mô hình mới khi có --save.

Chạy (trong thư mục ml, sau preprocess.py):
    python train_gb_compare.py --sample 0.1 --iters 100     # thử nhanh
    python train_gb_compare.py                              # đầy đủ (lâu: hơn 2 triệu dòng, 15 lớp)
Kết quả: results/gb_report.json và bảng so sánh với results/multiclass_report.json.
"""
import argparse
import json
import os
import time

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import classification_report, f1_score

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "ids", "processed")

ap = argparse.ArgumentParser()
ap.add_argument("--iters", type=int, default=200, help="số vòng boosting tối đa")
ap.add_argument("--lr", type=float, default=0.1)
ap.add_argument("--sample", type=float, default=1.0, help="tỉ lệ dữ liệu huấn luyện, để chạy thử nhanh")
ap.add_argument("--save", action="store_true", help="lưu models/gb_multiclass.pkl")
args = ap.parse_args()

X_train = np.load(os.path.join(DATA, "X_train.npy"))
X_test = np.load(os.path.join(DATA, "X_test.npy"))
y_train = np.load(os.path.join(DATA, "y_train_multi.npy"))
y_test = np.load(os.path.join(DATA, "y_test_multi.npy"))
labels = json.load(open(os.path.join(HERE, "models", "network_labels.json"), encoding="utf-8"))

if args.sample < 1.0:
    keep = np.random.default_rng(42).random(len(y_train)) < args.sample
    X_train, y_train = X_train[keep], y_train[keep]
    print(f"Chạy thử với {keep.sum():,} dòng ({args.sample:.0%}); kết quả này không dùng cho luận văn")
print(f"Train: {X_train.shape} | Test: {X_test.shape}")

t0 = time.time()
gb = HistGradientBoostingClassifier(max_iter=args.iters, learning_rate=args.lr, class_weight="balanced",
                                    early_stopping=True, validation_fraction=0.1, n_iter_no_change=10,
                                    random_state=42, verbose=1)
gb.fit(X_train, y_train)
print(f"Huấn luyện xong sau {time.time() - t0:.0f}s ({gb.n_iter_} vòng)")

pred = gb.predict(X_test)
present = sorted(set(y_test) | set(pred))
names = [labels[i] for i in present]
report = classification_report(y_test, pred, labels=present, target_names=names, output_dict=True, zero_division=0)
print(classification_report(y_test, pred, labels=present, target_names=names, zero_division=0))

out = os.path.join(HERE, "results", "gb_report.json")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=1)

rf_path = os.path.join(HERE, "results", "multiclass_report.json")
if os.path.isfile(rf_path):
    rf = json.load(open(rf_path, encoding="utf-8"))
    print(f"\n{'Lớp':<30}{'RF recall':>10}{'GB recall':>10}{'RF prec':>9}{'GB prec':>9}")
    for n in names:
        if n in rf:
            print(f"{n:<30}{rf[n]['recall']:>10.3f}{report[n]['recall']:>10.3f}{rf[n]['precision']:>9.3f}{report[n]['precision']:>9.3f}")
    print(f"{'Macro F1':<30}{rf['macro avg']['f1-score']:>10.3f}{report['macro avg']['f1-score']:>10.3f}")
if args.save:
    joblib.dump(gb, os.path.join(HERE, "models", "gb_multiclass.pkl"), compress=3)
    print("Đã lưu models/gb_multiclass.pkl (serve.py chưa dùng mô hình này)")
print(f"Đã ghi {out}")
print("Lưu ý: một lần chia, một hạt giống; Heartbleed, Infiltration, SQL Injection có 2 đến 7 mẫu kiểm thử nên không "
      "kết luận được theo từng lớp. Chênh lệch macro F1 nhỏ không chứng minh được mô hình nào tốt hơn.")