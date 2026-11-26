"""고장 유형 태그가 부품군과 얼마나 겹치는가 (점수화 결과 JSONL 필요).

사용: python -X utf8 scripts/mode_part_overlap.py data/interim/llm/<scores>.jsonl

- AUC: 부품군만 아는 예측기(폴드 밖)로 태그를 얼마나 맞히나. 0.5 = 부품군과 무관, 1.0 = 부품군이 곧 태그.
- 태그가 25건 미만이면 AUC를 생략한다. 표본이 수천 건은 되어야 의미가 있다.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MODES = ["fire_smoke", "propulsion_loss", "engine_damage", "transmission_drivetrain", "braking", "steering",
         "electrical_12v", "hv_battery_charging", "airbag_restraint", "unintended_accel_shift", "other"]

rows = []
n_lines = n_err = 0
for line in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(line)
    n_lines += 1
    p = r.get("parsed")
    if p is None:
        n_err += 1
        continue
    rows.append({"ODINO": str(r["ODINO"]), "unscorable": bool(p["unscorable"]), "sev": p["potential_severity"], "modes": p["failure_modes"]})
sc = pd.DataFrame(rows).drop_duplicates("ODINO", keep="last")
meta = pd.read_parquet(ROOT / "data/interim/complaints_prepared.parquet", columns=["ODINO", "part_groups"])
meta["ODINO"] = meta["ODINO"].astype(str)
df = sc.merge(meta, on="ODINO")
print(f"호출 결과 {n_lines}줄 · 파싱 실패 {n_err} · 점수 {len(sc)}건 · unscorable {int(sc.unscorable.sum())}")
df = df[(~df.unscorable) & (df.part_groups != "")].copy()
for m in MODES:
    df[m] = df.modes.apply(lambda L: m in L).astype(int)
df["sev_ge2"] = (df.sev >= 2).astype(int)
df["sev_ge3"] = (df.sev >= 3).astype(int)
one = df[~df.part_groups.str.contains(r"\|")].copy()  # 부품군이 하나뿐인 신고 (비교가 깨끗하다)
print(f"분석 대상 {len(df)}건 (점수 있음 + 부품군 있음), 그중 부품군 1개짜리 {len(one)}건 ({len(one)/len(df):.0%})\n")


def auc(y, s):
    y = np.asarray(y)
    n1, n0 = int(y.sum()), int(len(y) - y.sum())
    if n1 == 0 or n0 == 0:
        return np.nan
    rk = pd.Series(np.asarray(s, float)).rank().values
    return (rk[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def oof_group_auc(d, col, k=5, folds=5, seed=0, shrink=5):
    """부품군만 아는 예측기(그룹별 비율, 전체 비율 쪽으로 shrink)를 폴드 밖에서 평가한 AUC."""
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(d))
    pred = np.zeros(len(d))
    g = d.part_groups.values
    y = d[col].values
    for f in range(folds):
        te = idx[f::folds]
        tr = np.setdiff1d(idx, te)
        base = y[tr].mean()
        s = pd.DataFrame({"g": g[tr], "y": y[tr]}).groupby("g").y.agg(["sum", "count"])
        rate = (s["sum"] + shrink * base) / (s["count"] + shrink)
        pred[te] = pd.Series(g[te]).map(rate).fillna(base).values
    return auc(y, pred)


# A. 유형별: 건수, 가장 많은 부품군, 부품군만으로 맞히는 AUC
out = []
for m in MODES + ["sev_ge2", "sev_ge3"]:
    d = one
    n = int(d[m].sum())
    vc = d.loc[d[m] == 1, "part_groups"].value_counts()
    top, topn = (vc.index[0], int(vc.iloc[0])) if n else ("-", 0)
    cover = topn / int(d[d.part_groups == top].shape[0]) if n else np.nan
    out.append({"항목": m, "건수": n, "비율": n / len(d), "가장 많은 부품군": top, "그 부품군 몫": topn / n if n else np.nan,
                "그 부품군 안에서 이 태그 비율": cover, "부품군만으로 맞히는 AUC": oof_group_auc(d, m) if n >= 25 else np.nan})
A = pd.DataFrame(out)
pd.set_option("display.width", 250, "display.max_columns", 20)
print("A. 부품군 1개짜리 신고 기준 (AUC: 0.5=부품군과 무관, 1.0=부품군이 곧 태그; 건수 25 미만이면 생략)")
print(A.round(3).to_string(index=False))

# B. 큰 부품군 안에서 유형 분포
print("\nB. 큰 부품군 안에서 유형 태그가 붙은 비율 (행 합이 1이 아님: 한 신고에 태그가 여러 개 붙을 수 있음)")
top_groups = one.part_groups.value_counts().head(6).index
B = pd.DataFrame({g: one[one.part_groups == g][MODES + ["sev_ge2"]].mean() for g in top_groups}).T
B.insert(0, "건수", [int((one.part_groups == g).sum()) for g in top_groups])
print(B.round(2).to_string())

# C. 태그가 아예 안 붙은 신고, 여러 태그가 붙은 신고
nt = df.modes.apply(len)
print(f"\nC. 신고 한 건당 태그 수: 0개 {int((nt==0).sum())}건 · 1개 {int((nt==1).sum())}건 · 2개 이상 {int((nt>=2).sum())}건 (평균 {nt.mean():.2f})")
