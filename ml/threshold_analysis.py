"""Phân tích ngưỡng sinh cảnh báo của mô hình luồng mạng trên tập kiểm thử đã loại trùng.

So sánh hai quy tắc sinh cảnh báo tại nhiều ngưỡng:
  A: nhãn argmax khác BENIGN và xác suất của nhãn đó >= ngưỡng
  B: 1 - P(BENIGN) >= ngưỡng, nhãn là lớp tấn công có xác suất cao nhất (quy tắc đang dùng trong serve.py)
Kèm bảng hiệu chỉnh (calibration) của Random Forest: xác suất cao nhất so với tỉ lệ dự đoán đúng.

Chạy (trong thư mục ml, sau preprocess.py và train_multiclass.py):
    python threshold_analysis.py
    python threshold_analysis.py --sample 0.2     # chạy thử nhanh trên 20% tập kiểm thử
Kết quả: results/threshold_analysis.json
"""
import argparse
import json
import os

import joblib
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "ids", "processed")
THRESHOLDS = [0.5, 0.6, 0.7, 0.8, 0.9, 0.95]
FOCUS = ["Bot", "Web Attack - Brute Force", "Web Attack - XSS", "Web Attack - Sql Injection", "PortScan", "DDoS"]

ap = argparse.ArgumentParser()
ap.add_argument("--sample", type=float, default=1.0, help="tỉ lệ tập kiểm thử dùng để chạy thử")
ap.add_argument("--out", default=os.path.join(HERE, "results", "threshold_analysis.json"))
args = ap.parse_args()

for p in (os.path.join(DATA, "X_test.npy"), os.path.join(DATA, "y_test_multi.npy"),
          os.path.join(HERE, "models", "rf_multiclass.pkl"), os.path.join(HERE, "models", "network_labels.json")):
    if not os.path.isfile(p):
        raise SystemExit(f"Thiếu {os.path.relpath(p, HERE)}. Chạy preprocess.py rồi train_multiclass.py")

X = np.load(os.path.join(DATA, "X_test.npy"))
y = np.load(os.path.join(DATA, "y_test_multi.npy"))
model = joblib.load(os.path.join(HERE, "models", "rf_multiclass.pkl"))
model.set_params(verbose=0)
labels = json.load(open(os.path.join(HERE, "models", "network_labels.json"), encoding="utf-8"))
classes = [labels[int(c)] for c in model.classes_]
benign = classes.index("BENIGN")
pos = {int(c): j for j, c in enumerate(model.classes_)}
y_pos = np.array([pos[int(v)] for v in y])

if args.sample < 1.0:
    keep = np.random.default_rng(42).random(len(y_pos)) < args.sample
    X, y_pos = X[keep], y_pos[keep]
print(f"Tập kiểm thử: {len(y_pos):,} dòng")

proba = model.predict_proba(X)
is_benign = y_pos == benign
n_benign, n_attack = int(is_benign.sum()), int((~is_benign).sum())

# ── Quy tắc A và B: nhãn dự đoán và điểm so với ngưỡng ──
argmax = proba.argmax(axis=1)
score_a = proba.max(axis=1)
label_a = argmax
attack_only = proba.copy()
attack_only[:, benign] = -1.0
label_b = attack_only.argmax(axis=1)
score_b = 1.0 - proba[:, benign]


def evaluate(alert, label):
    out = {
        "fp_per_1000_benign": round(1000 * float(alert[is_benign].mean()), 3),
        "attack_with_alert_pct": round(100 * float(alert[~is_benign].mean()), 2),
        "alerts": int(alert.sum()),
        "per_class": {},
    }
    for name in FOCUS:
        if name not in classes:
            continue
        c = classes.index(name)
        support = int((y_pos == c).sum())
        flagged = alert & (label == c)
        tp = int((flagged & (y_pos == c)).sum())
        n_flag = int(flagged.sum())
        out["per_class"][name] = {
            "support": support,
            "recall": round(tp / support, 4) if support else None,
            "precision": round(tp / n_flag, 4) if n_flag else None,
        }
    return out


report = {"n_test": int(len(y_pos)), "n_benign": n_benign, "n_attack": n_attack, "rules": {}}
for rule, score, label, extra in (("A", score_a, label_a, label_a != benign), ("B", score_b, label_b, True)):
    report["rules"][rule] = {}
    for t in THRESHOLDS:
        alert = (score >= t) & extra
        report["rules"][rule][str(t)] = evaluate(alert, label)

# ── Hiệu chỉnh: xác suất cao nhất so với tỉ lệ đúng ──
edges = [0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0001]
calib = []
for lo, hi in zip(edges[:-1], edges[1:]):
    m = (score_a >= lo) & (score_a < hi)
    if m.any():
        calib.append({"bin": f"{lo:.2f}-{min(hi, 1.0):.2f}", "n": int(m.sum()),
                      "mean_confidence": round(float(score_a[m].mean()), 4),
                      "accuracy": round(float((argmax[m] == y_pos[m]).mean()), 4)})
report["calibration_argmax_probability"] = calib

os.makedirs(os.path.dirname(args.out), exist_ok=True)
with open(args.out, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=1)

# ── In bảng gọn ──
print(f"\nBENIGN {n_benign:,} | tấn công {n_attack:,}")
for rule in ("A", "B"):
    print(f"\nQuy tắc {rule}")
    print(f"{'Ngưỡng':>7} {'FP/1000':>8} {'Tấn công có CB%':>16}  " + "  ".join(f"{n[:14]:>14}" for n in FOCUS))
    for t in THRESHOLDS:
        r = report["rules"][rule][str(t)]
        cells = []
        for n in FOCUS:
            pc = r["per_class"].get(n, {})
            rc, pr = pc.get("recall"), pc.get("precision")
            cells.append(f"{'-' if rc is None else f'{rc:.2f}'}/{'-' if pr is None else f'{pr:.2f}'}".rjust(14))
        print(f"{t:>7} {r['fp_per_1000_benign']:>8} {r['attack_with_alert_pct']:>16}  " + "  ".join(cells))
print("(mỗi ô lớp: recall/precision)")
print("\nHiệu chỉnh (xác suất cao nhất so với tỉ lệ dự đoán đúng):")
for c in calib:
    print(f"  {c['bin']}: n={c['n']:,}  confidence TB={c['mean_confidence']:.3f}  đúng={c['accuracy']:.3f}")
print(f"\nĐã ghi {args.out}")
print("Lưu ý: số liệu trên tập kiểm thử 2017 đã loại trùng, một lần chia, một hạt giống; lớp ít mẫu (Sql Injection, "
      "Infiltration, Heartbleed) không đủ để kết luận theo từng lớp.")