"""Đo mô hình email hiện tại (models/email_svm.pkl) trên một bộ dữ liệu ngoài chưa dùng để huấn luyện.

Mục đích: có con số trung thực về phishing mới và thư do LLM viết, không huấn luyện lại gì.
Cần một file CSV có cột tiêu đề, nội dung và nhãn. Tên cột và giá trị nhãn khai báo qua tham số vì mỗi bộ dữ liệu
đặt khác nhau. Đọc README và giấy phép của bộ dữ liệu trước khi dùng.

Ví dụ:
    python eval_external_email.py --csv data/email/external/ten_bo.csv --subject-col subject --body-col body \
        --label-col label --spam-values phishing spam 1 --group-col year
Nhãn nào nằm trong --spam-values thì tính là spam/phishing (dương tính), còn lại là thư hợp lệ.
Kết quả: results/email_external_eval.json
"""
import argparse
import json
import os
import warnings

import joblib
import numpy as np
import pandas as pd

from email_features import html_to_text
from train_email import HTML_HINT, MAX_BODY, MAX_SUBJECT, make_texts, metrics

HERE = os.path.dirname(os.path.abspath(__file__))

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--csv", required=True)
ap.add_argument("--subject-col", default="subject")
ap.add_argument("--body-col", default="body")
ap.add_argument("--label-col", default="label")
ap.add_argument("--spam-values", nargs="+", default=["1", "spam", "phishing"],
                help="các giá trị nhãn được tính là spam/phishing (so sánh không phân biệt hoa thường)")
ap.add_argument("--group-col", default=None, help="cột để báo cáo riêng từng nhóm (ví dụ năm, nguồn, người/LLM)")
ap.add_argument("--max-rows", type=int, default=0, help="chỉ đọc N dòng đầu (0 là đọc hết)")
ap.add_argument("--model", default=os.path.join(HERE, "models", "email_svm.pkl"))
ap.add_argument("--out", default=os.path.join(HERE, "results", "email_external_eval.json"))
args = ap.parse_args()

if not os.path.isfile(args.model):
    raise SystemExit("Thiếu models/email_svm.pkl. Chạy python train_email.py trước")
try:
    df = pd.read_csv(args.csv, low_memory=False, nrows=args.max_rows or None)
except UnicodeDecodeError:
    df = pd.read_csv(args.csv, encoding="latin-1", low_memory=False, nrows=args.max_rows or None)
for col in (args.subject_col, args.body_col, args.label_col):
    if col not in df.columns:
        raise SystemExit(f"Không thấy cột '{col}'; cột hiện có: {list(df.columns)}")

spam_values = {str(v).strip().lower() for v in args.spam_values}
subject = df[args.subject_col].fillna("").astype(str).str.slice(0, MAX_SUBJECT)
body = [(html_to_text(b) if HTML_HINT.search(b) else b)[:MAX_BODY] for b in df[args.body_col].fillna("").astype(str)]
work = pd.DataFrame({"subject": subject.values, "body": body,
                     "y": df[args.label_col].astype(str).str.strip().str.lower().isin(spam_values).astype(int).values})
if args.group_col:
    if args.group_col not in df.columns:
        raise SystemExit(f"Không thấy cột nhóm '{args.group_col}'")
    work["group"] = df[args.group_col].astype(str).values
work = work[(work["subject"].str.strip() != "") | (work["body"].str.strip() != "")].reset_index(drop=True)
print(f"{len(work):,} thư, {100 * work['y'].mean():.1f}% tính là spam/phishing (nhãn dương: {sorted(spam_values)})")

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    pipe = joblib.load(args.model)
prob = pipe.predict_proba(make_texts(work))[:, 1]
y = work["y"].to_numpy()


def show(name, m):
    a, b = m["at_0.5"], m["at_0.8"]
    f = lambda v: "  -  " if v is None else f"{v:.3f}"
    pr = f"PR-AUC {m['pr_auc']:.4f}" if "pr_auc" in m else "chỉ có một lớp"
    print(f"  {name:<22} n={m['n']:<7} spam={m['spam']:<7}| @0.5 recall {f(a['recall'])} prec {f(a['precision'])} "
          f"| @0.8 recall {f(b['recall'])} prec {f(b['precision'])} | {pr}")


report = {"file": os.path.basename(args.csv), "spam_values": sorted(spam_values), "overall": metrics(y, prob)}
show("tất cả", report["overall"])
if args.group_col:
    report["by_group"] = {}
    for g, idx in work.groupby("group").groups.items():
        idx = np.asarray(list(idx))
        if len(idx) >= 30:
            report["by_group"][str(g)] = metrics(y[idx], prob[idx])
            show(f"{args.group_col}={g}"[:22], report["by_group"][str(g)])

os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
with open(args.out, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=1)
print(f"Đã ghi {args.out}")
print("Lưu ý: chỉ là thử trên một bộ ngoài, chủ yếu thư tiếng Anh; không chứng minh bắt được phishing nói chung.")