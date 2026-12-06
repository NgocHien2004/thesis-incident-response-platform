"""Đọc một bộ dữ liệu email dạng JSON, in cấu trúc (cột, giá trị nhãn) và ghi ra CSV để dùng với eval_external_email.py.

Hỗ trợ: mảng đối tượng, đối tượng chứa một mảng (ví dụ {"emails": [...]}), hoặc JSON Lines (mỗi dòng một đối tượng).
Trường lồng nhau được làm phẳng (a.b), trường dạng danh sách hoặc đối tượng được ghi thành chuỗi JSON.

Ví dụ:
    python prepare_external_json.py --json data\\email\\external\\PhishFuzzer\\PhishFuzzer_emails_entity_rephrased_v1.json --out data\\email\\external\\phishfuzzer_rephrased.csv
"""
import argparse
import json
import os

import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--json", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args()


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = [json.loads(line) for line in text.splitlines() if line.strip()]   # JSON Lines
    if isinstance(data, dict):
        lists = {k: v for k, v in data.items() if isinstance(v, list) and v and isinstance(v[0], dict)}
        if not lists:
            raise SystemExit(f"JSON là một đối tượng nhưng không có khóa nào chứa mảng đối tượng; các khóa: {list(data)[:20]}")
        key = max(lists, key=lambda k: len(lists[k]))
        print(f"Dùng khóa '{key}' ({len(lists[key]):,} phần tử); các khóa khác: {[k for k in data if k != key]}")
        data = lists[key]
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        raise SystemExit("Không nhận ra cấu trúc: cần một mảng đối tượng")
    return data


records = load(args.json)
df = pd.json_normalize(records)
for col in df.columns:
    if df[col].map(lambda v: isinstance(v, (list, dict))).any():
        df[col] = df[col].map(lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)

print(f"\n{len(df):,} dòng, {len(df.columns)} cột")
print("\nCác cột (kiểu, số giá trị khác nhau, ví dụ cắt ngắn):")
for col in df.columns:
    sample = str(df[col].dropna().iloc[0])[:60].replace("\n", " ") if df[col].notna().any() else ""
    print(f"  {col:<32} {str(df[col].dtype):<8} {df[col].nunique():>7}   {sample!r}")
print("\nCột có tối đa 15 giá trị khác nhau (ứng viên cho cột nhãn):")
for col in df.columns:
    if df[col].nunique() <= 15:
        print(f"  {col}: {df[col].value_counts(dropna=False).to_dict()}")

os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
df.to_csv(args.out, index=False, encoding="utf-8")
print(f"\nĐã ghi {args.out}")