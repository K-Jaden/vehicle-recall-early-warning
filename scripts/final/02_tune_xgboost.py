"""02 XGBoost 설정 고르기: 2021-12까지의 데이터만, 시간 순서 교차검증 3번, 48가지 설정을 PR-AUC로 비교

    폴드 (학습 끝 → 검증 1년, 사이 6개월은 정답이 아직 정해지지 않아 비운다)
        1  ~2017-06 → 2018-01 ~ 2018-12
        2  ~2018-12 → 2019-07 ~ 2020-06
        3  ~2020-06 → 2021-01 ~ 2021-12
    후보  나무 수 200 · 500 × 학습률 0.03 · 0.1 × 깊이 2 · 4 · 6 × 잎 최소 가중치 1 · 5 × 양성 가중 없음 · 있음 = 48가지

이 탐색은 모델을 비교하던 단계의 정답('6개월 안 첫 리콜', 위험 여부와 상관없이)과 입력 28개
(신고 수 5 + 부품 21 + 위험 신고 수 2)로 했다. 여기서 고른 설정(나무 200 · 학습률 0.03 · 깊이 2 · 잎 최소 가중치 5 · 양성 가중)을
03_early_warning.py의 최종 모델(위험한 리콜 정답 · 입력 14개)에 그대로 쓴다.

실행    python -X utf8 scripts/final/02_tune_xgboost.py      (몇 분 걸린다)
결과    reports/final/XGBoost_설정탐색.csv
"""
import numpy as np
import pandas as pd
from sklearn.model_selection import GridSearchCV
from xgboost import XGBClassifier

from common import PANEL, RESULT_OUT, mon

SEED = 42
FIT_END = mon("2021-12")
CV_FOLDS = [("2017-06", "2018-01", "2018-12"),
            ("2018-12", "2019-07", "2020-06"),
            ("2020-06", "2021-01", "2021-12")]

p = pd.read_csv(PANEL, encoding="utf-8-sig")
p["m"] = p["기준월"].map(mon)
p["kid"] = p.groupby(["차종", "부품"]).ngroup()
p = p.sort_values(["kid", "m"]).reset_index(drop=True)
part = [c for c in p.columns if c.startswith("부품_")]
feats = ["신고수", "신고_3개월", "신고_6개월", "신고_12개월", "누적신고"] + part + ["sev_ge2_last3", "sev_ge2_prev3"]   # 28개

fit = p[p.m <= FIT_END].reset_index(drop=True)
folds = []
for tr_end, a, b in CV_FOLDS:
    tr = np.flatnonzero(fit.m <= mon(tr_end))
    va = np.flatnonzero(fit.m.between(mon(a), mon(b)))
    folds.append((tr, va))
    print(f"폴드 학습 ~{tr_end} {len(tr):,}행 / 검증 {a} ~ {b} {len(va):,}행 (양성 {fit.y.iloc[va].sum()})")

pos_ratio = float((fit.y == 0).sum() / (fit.y == 1).sum())
grid = {"n_estimators": [200, 500], "learning_rate": [0.03, 0.1], "max_depth": [2, 4, 6],
        "min_child_weight": [1, 5], "scale_pos_weight": [1, pos_ratio]}
est = XGBClassifier(random_state=SEED, n_jobs=1, subsample=0.8, colsample_bytree=0.8, eval_metric="logloss", tree_method="hist")
gs = GridSearchCV(est, grid, scoring="average_precision", cv=folds, n_jobs=-1, refit=False)
gs.fit(fit[feats], fit.y)

res = pd.DataFrame(gs.cv_results_["params"])
res["양성 가중"] = np.where(res.pop("scale_pos_weight") > 1, "있음", "없음")
res = res.rename(columns={"n_estimators": "나무 수", "learning_rate": "학습률", "max_depth": "깊이", "min_child_weight": "잎 최소 가중치"})
res["검증 PR-AUC 평균"] = gs.cv_results_["mean_test_score"]
for i in range(len(folds)):
    res[f"폴드 {i + 1}"] = gs.cv_results_[f"split{i}_test_score"]
res = res.sort_values("검증 PR-AUC 평균", ascending=False).reset_index(drop=True)
res.insert(0, "순위", res.index + 1)

RESULT_OUT.mkdir(parents=True, exist_ok=True)
res.to_csv(RESULT_OUT / "XGBoost_설정탐색.csv", index=False, encoding="utf-8-sig")
s = res["검증 PR-AUC 평균"]
print(f"\n{len(res)}가지 설정의 검증 PR-AUC: 1위 {s.iloc[0]:.4f} · 2위 {s.iloc[1]:.4f} · 중앙값 {s.median():.4f} · 꼴찌 {s.iloc[-1]:.4f}")
print("고른 설정:", res.iloc[0, 1:6].to_dict())
print("\n학습률 x 깊이별 평균\n" + res.pivot_table(index="학습률", columns="깊이", values="검증 PR-AUC 평균").to_string(float_format="{:.3f}".format))
print(f"\n저장: {RESULT_OUT / 'XGBoost_설정탐색.csv'}")
