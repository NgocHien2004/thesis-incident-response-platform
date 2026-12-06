import argparse
import glob
import json
import os

import joblib
import numpy as np
import pandas as pd

THRESHOLD = 0.80                          # trùng threshold_network mặc định
N_ALERT, N_BENIGN, N_BELOW = 150, 140, 10 # 150 cảnh báo | 140 bình thường + 10 dưới ngưỡng = 150
CANDIDATES = 2000                         # số luồng thử mỗi nhãn, mỗi file CSV gốc
SEED = 7
OUT = "mau_demo_300"

ap = argparse.ArgumentParser()
ap.add_argument("--models", nargs="+", default=["models/rf_multiclass.pkl"],
                help="một hoặc nhiều file mô hình; chỉ chọn dòng mà TẤT CẢ mô hình đều dự đoán đúng")
args = ap.parse_args()

for p in ("data/ids/processed/scaler.pkl", "data/ids/processed/feature_cols.pkl",
          "models/network_labels.json", *args.models):
    if not os.path.isfile(p):
        raise SystemExit(f"Thiếu {p}. Chạy preprocess.py rồi train_multiclass.py")

scaler = joblib.load("data/ids/processed/scaler.pkl")
features = [str(c) for c in joblib.load("data/ids/processed/feature_cols.pkl")]
models = [joblib.load(p) for p in args.models]
for m in models:
    m.set_params(verbose=0)
labels = json.load(open("models/network_labels.json", encoding="utf-8"))
classes = [labels[int(c)] for c in models[0].classes_]
if any(list(m.classes_) != list(models[0].classes_) for m in models):
    raise SystemExit("Các mô hình có tập lớp khác nhau")
benign_idx = classes.index("BENIGN")


def clean(name):  # giống train_multiclass.py
    name = str(name).replace("\ufffd", "-").replace("\u2013", "-")
    return " ".join(name.split())


frames = []
for f in sorted(glob.glob("data/ids/raw/*.csv")):
    d = pd.read_csv(f, low_memory=False)
    d.columns = d.columns.str.strip()
    for _, g in d.groupby("Label"):
        frames.append(g.sample(min(len(g), CANDIDATES), random_state=SEED))
cand = pd.concat(frames, ignore_index=True)
cand["Label"] = cand["Label"].map(clean)
cand[features] = cand[features].replace([np.inf, -np.inf], np.nan).fillna(0)

# Quy tắc B (giống ml/serve.py): P(tấn công) = 1 - P(BENIGN); đủ 0,5 thì nhãn là lớp tấn công cao nhất.
# Tính riêng cho từng mô hình; một dòng chỉ được chọn khi mọi mô hình đều thỏa điều kiện.
X = scaler.transform(cand[features].to_numpy(dtype=float))
ok_alert = np.ones(len(cand), dtype=bool)    # mọi mô hình: đúng nhãn tấn công và đạt ngưỡng
ok_benign = np.ones(len(cand), dtype=bool)   # mọi mô hình: dự đoán BENIGN
ok_below = np.ones(len(cand), dtype=bool)    # mọi mô hình: có tấn công nhưng dưới ngưỡng
for k, model in enumerate(models):
    proba = model.predict_proba(X)
    p_attack = 1.0 - proba[:, benign_idx]
    attack_only = proba.copy()
    attack_only[:, benign_idx] = -1.0
    best_attack = attack_only.argmax(axis=1)
    is_attack = p_attack >= 0.5
    pred = np.where(is_attack, [classes[b] for b in best_attack], "BENIGN")
    conf = np.where(is_attack, p_attack, proba[:, benign_idx]).round(4)
    ok_alert &= (pred != "BENIGN") & (pred == cand["Label"].to_numpy()) & (conf >= THRESHOLD)
    ok_benign &= (pred == "BENIGN") & (cand["Label"].to_numpy() == "BENIGN")
    ok_below &= (pred != "BENIGN") & (conf < THRESHOLD)
    if k == 0:
        cand["pred"], cand["conf"] = pred, conf

pool = cand[ok_alert]
groups = {l: g.sample(frac=1, random_state=SEED) for l, g in pool.groupby("pred")}

# Lấy luân phiên giữa các loại tấn công để dữ liệu đa dạng
picked, i = [], 0
while len(picked) < N_ALERT and any(len(g) > i for g in groups.values()):
    for g in groups.values():
        if i < len(g) and len(picked) < N_ALERT:
            picked.append(g.iloc[i])
    i += 1
alerts = pd.DataFrame(picked)

benign = cand[ok_benign].sample(N_BENIGN, random_state=SEED)
below = cand[ok_below].sample(min(N_BELOW, int(ok_below.sum())), random_state=SEED)

demo = pd.concat([alerts, benign, below]).sample(frac=1, random_state=SEED).reset_index(drop=True)
out = demo[features + ["Label"]]
out.to_csv(OUT + ".csv", index=False)
out.to_json(OUT + ".json", orient="records", force_ascii=False, indent=1)

print(f"Đã tạo {OUT}.csv và {OUT}.json: {len(demo)} dòng")
print(f"Kỳ vọng với ngưỡng {THRESHOLD} (quy tắc B): {len(alerts)} cảnh báo / {len(demo)} dòng")
print(alerts["pred"].value_counts().to_string())