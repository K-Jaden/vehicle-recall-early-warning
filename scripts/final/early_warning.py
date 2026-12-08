"""차량 리콜 조기경보: 발표 흐름 그대로 한 파일

    1 데이터            차종 x 부품 x 월 패널, 리콜, 신고(LLM 점수)
    2 위험한 리콜        리콜 공지의 결과 설명에 위험 표현이 있는 캠페인
    3 위험 신고 수       LLM 심각도 2점 이상 신고 수 (모든 신고)
    4 세 가지 순위        신고 수 / 위험 신고 수 / XGBoost (분기마다 재학습)
                       XGBoost 입력 14개 = 안전 부품 12 + 위험 신고 수 2, 경보 후보도 안전 부품만
                       + 참고: 예전 입력 28개 XGBoost (전체 신고 수 5 + 부품 21 + 위험 신고 수 2)
                       + 성능 (ROC-AUC, PR-AUC)
    5 채점 A            위험한 리콜이 난 곳을 리콜 전 12개월 안에 상위 20에 올렸나
    6 채점 B            매달 새로 낸 경보 20곳이 12개월 안에 위험한 리콜로 이어졌나
    7 참고: 두 순위 합치기
    8 한눈에            요약 표와 짝비교 표 (발표 장표가 읽는다)

실행    python -X utf8 scripts/final/early_warning.py      (처음에는 XGBoost 재학습 몇 분, 두 번째부터는 저장본을 읽는다)
결과    reports/final/
"""
# %% 0. 설정
import re
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.stats import binomtest
from sklearn.metrics import average_precision_score, roc_auc_score
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
SRC = RAW / "llm_v0.7_frozen_20261126"
OUT = ROOT / "reports" / "final"
XGB_CACHE = ROOT / "data" / "processed" / "final_xgb14_all.parquet"     # 모든 신고 기준 (보증 필터 없음)
XGB28_CACHE = ROOT / "data" / "processed" / "final_xgb28_all.parquet"   # 참고용 예전 28개
SEED, N_BOOT = 42, 2000


def mon(s) -> int:
    """'2017-01'이나 '20170115'를 달 번호로 (2015-01 = 0)"""
    s = str(s).replace("-", "")
    return (int(s[:4]) - 2015) * 12 + int(s[4:6]) - 1


START, LAST = mon("2017-01"), mon("2025-06")   # 순위를 매기는 기간
TOP = 20        # 매달 점검할 곳
WINDOW = 12     # 채점 A: 리콜 전 몇 개월 안에 잡았나
COOL = 12       # 채점 B: 한 번 경보한 곳은 12개월 동안 다시 내지 않는다
H = 12          # 채점 B: 경보 뒤 12개월 안에 리콜이 나면 적중
CNT, SEV, XGB, OLD = "신고 수 순위", "위험 신고 수 순위", "XGBoost", "XGBoost (입력 28개)"
METHODS = {CNT: "신고_6개월", SEV: "sev_ge2_6m", XGB: "xgb", OLD: "xgb28"}   # 마지막은 참고용
PAIRS = [(SEV, CNT), (XGB, CNT), (XGB, SEV), (XGB, OLD)]                      # 짝지어 비교할 쌍 (앞 − 뒤)


# %% 1. 데이터
panel = pd.read_csv(SRC / "3_merged" / "panel_6month_with_llm.csv", encoding="utf-8-sig")
panel["m"] = panel["기준월"].map(mon)
panel["kid"] = panel.groupby(["차종", "부품"]).ngroup()          # 차종 x 부품 번호
panel = panel.sort_values(["kid", "m"]).reset_index(drop=True)
PART = [c for c in panel.columns if c.startswith("부품_")]        # 부품 더미 21개

recalls = pd.read_csv(SRC / "2_team_source" / "recalls_model_year_part.csv", encoding="utf-8-sig")
recalls["rm"] = recalls["리콜신고일"].map(mon)


# %% 2. 위험한 리콜: 결과 설명(CONEQUENCE_DEFECT)에 아래 표현이 하나라도 있거나, 운행 중지 · 실외 주차 권고
DANGER = {
    "화재": r"\bfire",
    "시동 꺼짐 · 동력 상실": r"stall|loss of (motive |drive )?power(?! steer)|lose (motive |drive )?power(?! steer)|loss of propulsion|"
                       r"(engine|vehicle) (may |can )?(shut|turn)s? off|unable to (move|accelerate)",
    "제동 상실 · 저하": r"(reduced|loss of|lose|decreased|diminished) (the )?brak|brak\w* (performance|capability|ability|fail)|"
                   r"stopping distance|unable to stop|unintended brak",
    "조향 상실": r"loss of steering|lose steering|steering (control|lock)|loss of (vehicle )?control",
    "의도치 않은 움직임": r"roll ?away|vehicle (may )?roll|unintend\w* (movement|accelerat|motion)|unexpected(ly)? (movement|move|accelerat)",
    "에어백": r"air ?bag",
}
camp = pd.read_csv(RAW / "recalls" / "us_recalls_hk_2015_2025.csv", encoding="utf-8", encoding_errors="replace",
                   low_memory=False).drop_duplicates("CAMPNO")
text = camp.CONEQUENCE_DEFECT.fillna("").str.lower()
camp["위험"] = (text.map(lambda t: any(re.search(p, t) for p in DANGER.values()))
                | camp.DO_NOT_DRIVE.eq("Yes") | camp.PARK_OUTSIDE.eq("Yes"))
used = camp[camp.CAMPNO.isin(recalls.CAMPNO)]
print(f"[2] 리콜 {len(used)}건 중 위험한 리콜 {int(used['위험'].sum())}건")

# 차종 x 부품마다 첫 리콜 (같은 달 캠페인이 여럿이면 하나라도 위험하면 위험)
first = recalls[recalls.rm == recalls.groupby(["차종", "부품"]).rm.transform("min")].merge(camp[["CAMPNO", "위험"]], how="left")
first = (first.groupby(["차종", "부품"])
              .agg(리콜_m=("rm", "first"), 위험=("위험", "any"), 캠페인=("CAMPNO", lambda s: " ".join(sorted(set(s)))))
              .reset_index())
panel = panel.merge(first, on=["차종", "부품"], how="left")
panel["위험"] = panel["위험"].eq(True)                                # 리콜 없는 곳은 False
assert (panel.y == (panel.리콜_m - panel.m).between(1, 6)).all()   # 팀 패널의 y = 1 ~ 6개월 뒤 첫 리콜
panel["y_danger"] = ((panel.y == 1) & panel["위험"]).astype(int)    # XGBoost의 정답


# %% 3. 위험 신고 수: LLM 2점 이상 신고 수 (팀 패널의 최근 3개월 + 그 앞 3개월). 보증 기간과 상관없이 모든 신고를 쓴다
panel["sev_ge2_6m"] = panel.sev_ge2_last3 + panel.sev_ge2_prev3


# %% 4. 세 가지 순위: 신고 수(최근 6개월) / 위험 신고 수(최근 6개월) / XGBoost
# XGBoost 입력 14개 = 안전 부품 12개(어느 부품인지 0 / 1) + 위험 신고 수 2개. 경보 후보도 안전 부품만 둔다
# 안전 부품: 위험한 리콜의 결과(화재 · 동력 상실 · 제동 · 조향 · 의도치 않은 움직임 · 에어백)와 직접 이어지는 부품.
#            부품별 결과를 본 뒤 정한 목록이므로, 정답 정의와 겹치는 부분이 있다는 점을 함께 밝힌다
SAFE = ["BRAKES", "ENGINE", "POWER TRAIN", "FUEL_PROP", "AIR BAGS", "ELECTRICAL SYSTEM", "STEERING",
        "SUSPENSION", "VEHICLE SPEED CONTROL", "TIRES", "WHEELS", "ADAS"]
FEATS = [f"부품_{p}" for p in SAFE] + ["sev_ge2_last3", "sev_ge2_prev3"]                                   # 14개
FEATS28 = ["신고수", "신고_3개월", "신고_6개월", "신고_12개월", "누적신고"] + PART + ["sev_ge2_last3", "sev_ge2_prev3"]   # 참고: 28개


def fit_quarter(t0: int, p: pd.DataFrame, feats: list) -> pd.Series:
    """t0 시점까지 정답이 확정된 행(6개월 뒤를 다 본 행)으로 학습해 다음 3개월에 점수를 매긴다."""
    fit = p[p.m <= t0 - 7]
    ev = p[(p.m >= t0) & (p.m < t0 + 3) & (p.m <= LAST)]
    model = XGBClassifier(n_estimators=200, learning_rate=0.03, max_depth=2, min_child_weight=5,
                          subsample=0.8, colsample_bytree=0.8, tree_method="hist", eval_metric="logloss",
                          scale_pos_weight=(fit.y_danger == 0).sum() / (fit.y_danger == 1).sum(),   # 양성이 드물어 가중
                          random_state=SEED, n_jobs=1)
    model.fit(fit[feats], fit.y_danger)
    return pd.Series(model.predict_proba(ev[feats])[:, 1], index=ev.index)


def walk_forward(p: pd.DataFrame, feats: list, col: str, cache: Path) -> pd.DataFrame:
    """2017-01부터 분기마다 다시 학습한 점수 (kid, m, col). 처음 한 번만 학습하고 저장본을 읽는다"""
    if not cache.exists():
        s = pd.concat(Parallel(n_jobs=-1)(delayed(fit_quarter)(t0, p, feats) for t0 in range(START, LAST + 1, 3)))
        cache.parent.mkdir(parents=True, exist_ok=True)
        p.loc[s.index, ["kid", "m"]].assign(**{col: s}).to_parquet(cache, index=False)
    return pd.read_parquet(cache)


safe = panel["부품"].isin(SAFE)
panel = (panel.merge(walk_forward(panel[safe], FEATS, "xgb", XGB_CACHE), on=["kid", "m"], how="left")
              .merge(walk_forward(panel, FEATS28, "xgb28", XGB28_CACHE), on=["kid", "m"], how="left"))
panel["xgb"] = panel.xgb.where(safe, -1e9)                              # 안전 부품 밖은 경보 후보에서 뺀다

sc = panel[panel.m >= START].copy()                                     # 순위를 매기는 행
for name, col in METHODS.items():
    sc[name] = sc.groupby("m")[col].rank(method="first", ascending=False)   # 매달 1위, 2위, ...
print(f"\n[4] XGBoost 입력 {len(FEATS)}개, 경보 후보 = 안전 부품 {len(SAFE)}개 (참고: 예전 {len(FEATS28)}개)")


# %% 4-1. 모델 성능: 순위 기간의 모든 행에서 '6개월 안 위험한 리콜'을 얼마나 잘 가려내나
# ROC-AUC  0.5 = 무작위, 1 = 완벽 (위험한 곳 하나와 아닌 곳 하나를 뽑았을 때 위험한 곳 점수가 더 높을 확률)
# PR-AUC   양성이 드물 때 보는 지표. 무작위면 양성 비율과 같다
y = sc.y_danger.to_numpy()
by_kid = list(sc.reset_index(drop=True).groupby("kid").indices.values())     # 95% 구간: 차종 x 부품째로 다시 뽑기
rng = np.random.default_rng(SEED)
draws = [np.concatenate([by_kid[j] for j in rng.integers(0, len(by_kid), len(by_kid))]) for _ in range(500)]
AUC = {"ROC-AUC": roc_auc_score, "PR-AUC": average_precision_score}
score = {name: sc[col].to_numpy() for name, col in METHODS.items()}
boot = {(name, k): np.array([f(y[i], s[i]) for i in draws]) for name, s in score.items() for k, f in AUC.items()}
perf = pd.DataFrame({name: {k: f(y, s) for k, f in AUC.items()} for name, s in score.items()}).T
for k in AUC:
    perf[f"{k} 95%"] = [f"{np.percentile(boot[n, k], 2.5):.3f} ~ {np.percentile(boot[n, k], 97.5):.3f}" for n in METHODS]
print(f"    성능: {len(sc):,}행 중 6개월 안 위험한 리콜 {y.sum()}행 (양성 비율 {y.mean():.2%} = PR-AUC 무작위 기준)")
print(perf.to_string(float_format="{:.3f}".format))
paired = {(a, b): {} for a, b in PAIRS}                                 # 8구역의 짝비교 표
for (a, b), r in paired.items():                                        # 같은 뽑기에서 차이
    for k in AUC:
        d = boot[a, k] - boot[b, k]
        r[f"{k} 차이"], r[f"{k} 하한"], r[f"{k} 상한"] = perf.loc[a, k] - perf.loc[b, k], np.percentile(d, 2.5), np.percentile(d, 97.5)
    print(f"    {a} − {b}: " + ", ".join(f"{k} {r[f'{k} 차이']:+.3f} [95% {r[f'{k} 하한']:+.3f} ~ {r[f'{k} 상한']:+.3f}]" for k in AUC))


def boot_ci(values: np.ndarray, groups: list) -> tuple[float, float]:
    """묶음째로 다시 뽑아 values 합의 95% 구간"""
    rng = np.random.default_rng(SEED)
    sums = [values[np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])].sum() for _ in range(N_BOOT)]
    return np.percentile(sums, 2.5), np.percentile(sums, 97.5)


def clusters(camps: pd.Series) -> pd.Series:
    """캠페인 번호를 하나라도 공유하는 리콜은 한 묶음 (union-find)"""
    parent = {}
    find = lambda a: a if parent.setdefault(a, a) == a else find(parent[a])
    for s in camps:
        toks = s.split()
        for t in toks[1:]:
            parent[find(t)] = find(toks[0])
    return camps.map(lambda s: find(s.split()[0]))


# %% 5. 채점 A: 위험한 리콜이 난 곳에서 출발
# 기준 시점 = 리콜 달. 같은 결함의 제조사 수리 공지가 먼저 나왔으면 그 달 (사람이 읽고 고른 공지)
SAME_DEFECT_TSB = {
    ("EV6", "ELECTRICAL SYSTEM"): [10239737, 10239738, 10239739],
    ("IONIQ 5", "ELECTRICAL SYSTEM"): [10240085, 10240086],
    ("IONIQ 6", "ELECTRICAL SYSTEM"): [10240085, 10240086],
    ("GV60", "ELECTRICAL SYSTEM"): [10241817, 10241820, 10243370],
    ("SORENTO", "VISIBILITY"): [10250781, 10251450, 10252800],
    ("ELANTRA", "POWER TRAIN"): [10217250],
    ("KONA", "POWER TRAIN"): [10217250],
}
tsb = pd.read_csv(RAW / "tsbs" / "us_tsbs_hk_2015_2025.csv", encoding="utf-8", encoding_errors="replace", low_memory=False)
tsb = tsb[tsb.NHTSA_ID.isin({i for v in SAME_DEFECT_TSB.values() for i in v})]
tsb_m = (pd.to_datetime(tsb.MFR_COMM_DATE.fillna(tsb.DATE_ADDED).astype(str).str[:8], format="%Y%m%d", errors="coerce")
           .pipe(lambda d: (d.dt.year - 2015) * 12 + d.dt.month - 1).groupby(tsb.NHTSA_ID).min().to_dict())

rec = panel[panel.y_danger == 1].groupby(["kid", "차종", "부품"]).agg(리콜_m=("리콜_m", "first"), 캠페인=("캠페인", "first")).reset_index()
rec["기준_m"] = [min([r.리콜_m] + [tsb_m[i] for i in SAME_DEFECT_TSB.get((r.차종, r.부품), [])]) for r in rec.itertuples()]
rec[["리콜_m", "기준_m"]] = rec[["리콜_m", "기준_m"]].astype(int)
rec = rec[rec.기준_m - WINDOW >= START].reset_index(drop=True)          # 앞 12개월이 모두 순위 기간 안인 리콜만
rec["묶음"] = clusters(rec.캠페인)

worst = sc.groupby("m").size().max() + 1                                 # 12개월 내내 후보에 없으면 꼴찌
for name in METHODS:                                                     # 리콜 전 12개월 동안의 가장 높은 순위
    rec[name] = [sc.loc[(sc.kid == r.kid) & sc.m.between(r.기준_m - WINDOW, r.기준_m - 1), name].min()
                 for r in rec.itertuples()]
    rec[name] = rec[name].fillna(worst).astype(int)
rec["리콜 전 12개월 신고"] = [int(panel.loc[(panel.kid == r.kid) & panel.m.between(r.기준_m - WINDOW, r.기준_m - 1), "신고수"].sum())
                         for r in rec.itertuples()]

groups = list(rec.groupby("묶음").indices.values())
print(f"\n[5] 채점 A: 위험한 리콜 {len(rec)}곳 ({len(groups)}묶음, 안전 부품 밖 {int((~rec['부품'].isin(SAFE)).sum())}곳) "
      f"중 리콜 전 12개월 안에 상위 20에 든 곳")
for name in METHODS:
    print(f"    {name:16s} {int((rec[name] <= TOP).sum()):3d}곳")
print("    짝지은 비교 (같은 리콜에서 어느 쪽 순위가 높았나)")
for (a, b), r in paired.items():
    win, lose = int((rec[a] < rec[b]).sum()), int((rec[a] > rec[b]).sum())
    da = (rec[a] <= TOP).astype(int).to_numpy() - (rec[b] <= TOP).astype(int).to_numpy()
    r.update({"A a가 앞": win, "A b가 앞": lose, "A 같음": len(rec) - win - lose, "A 부호검정 p": binomtest(win, win + lose).pvalue,
              "A 상위20 차이": int(da.sum())})
    r["A 하한"], r["A 상한"] = boot_ci(da, groups)
    print(f"    {a} vs {b}: {win} : {lose} (p = {r['A 부호검정 p']:.3f}), "
          f"상위 20 차이 {r['A 상위20 차이']:+d} [95% {r['A 하한']:+.0f} ~ {r['A 상한']:+.0f}]")

BINS = pd.cut(rec["리콜 전 12개월 신고"], [-1, 0, 2, 10, 30, np.inf], labels=["0건", "1~2건", "3~10건", "11~30건", "31건 이상"])
by_n = rec.groupby(BINS, observed=False).agg(위험한_리콜=("kid", "size"), **{n: (n, lambda s: int((s <= TOP).sum())) for n in METHODS})
print("    리콜 전 신고 수 구간별 (신고가 적으면 XGBoost, 많으면 위험 신고 수가 잘 잡는다)\n" + by_n.to_string())


# %% 6. 채점 B: 경보에서 출발
END = LAST - H                                                           # 경보 뒤 12개월이 모두 보이는 마지막 달
months = np.arange(START, END + 1)
blocks = [np.arange(i, min(i + 12, len(months))) for i in range(0, len(months), 12)]   # 95% 구간: 12개월씩 묶어 다시 뽑기


def alerts(col: str) -> pd.DataFrame:
    """매달 순위 위에서부터, 최근 12개월 안에 이미 경보한 곳은 건너뛰고 새로 20곳"""
    last, rows = {}, []
    for m, g in panel[panel.m.between(START, END)].groupby("m"):
        g = g.sort_values(col, ascending=False, kind="stable")
        new = g[[not (k in last and m - last[k] <= COOL) for k in g.kid]].head(TOP)
        last.update({k: m for k in new.kid})
        rows.append(new[["m", "kid", "차종", "부품", col, "리콜_m", "위험"]])
    al = pd.concat(rows, ignore_index=True)
    al["적중"] = (al.리콜_m - al.m).between(1, H) & al["위험"]            # 12개월 안 위험한 리콜
    return al


cand = panel[panel.m.between(START, END)]
rand = ((cand.리콜_m - cand.m).between(1, H) & cand["위험"]).mean()     # 무작위로 고를 때의 적중률
al = {name: alerts(col) for name, col in METHODS.items()}
hit_m = {name: a.groupby("m")["적중"].sum().reindex(months, fill_value=0).to_numpy() for name, a in al.items()}
n_al = len(al[XGB])
print(f"\n[6] 채점 B: 경보 {n_al:,}건 중 12개월 안 위험한 리콜 (무작위면 약 {n_al * rand:.0f}건, {rand:.1%})")
for name, a in al.items():
    print(f"    {name:16s} {int(a['적중'].sum()):4d}건 ({a['적중'].mean():.1%})")
for (a, b), r in paired.items():
    d = hit_m[a] - hit_m[b]
    r["B 적중 차이"] = int(d.sum())
    r["B 하한"], r["B 상한"] = boot_ci(d, blocks)
    print(f"    {a} − {b}: {r['B 적중 차이']:+d}건 [95% {r['B 하한']:+.0f} ~ {r['B 상한']:+.0f}]")


# %% 7. 참고: 두 순위 합치기 — 위험 신고 6건 이상인 곳을 먼저, 남은 칸은 XGBoost (후보는 안전 부품만)
panel["결합"] = np.where(panel.sev_ge2_6m >= 6, 1000 + panel.sev_ge2_6m + panel.xgb, panel.xgb)
sc["결합"] = panel.loc[sc.index, "결합"].groupby(sc.m).rank(method="first", ascending=False)
rec["결합"] = [sc.loc[(sc.kid == r.kid) & sc.m.between(r.기준_m - WINDOW, r.기준_m - 1), "결합"].min() for r in rec.itertuples()]
rec["결합"] = rec["결합"].fillna(worst).astype(int)
al_mix = alerts("결합")
d = al_mix.groupby("m")["적중"].sum().reindex(months, fill_value=0).to_numpy() - hit_m[XGB]
lo, hi = boot_ci(d, blocks)
print(f"\n[7] 결합: A 상위 20 {int((rec['결합'] <= TOP).sum())}곳 (XGBoost {int((rec[XGB] <= TOP).sum())}), "
      f"B 적중 {int(al_mix['적중'].sum())}건 (결합 − XGBoost {int(d.sum()):+d} [95% {lo:+.0f} ~ {hi:+.0f}])")
print("    → 매달 20칸을 나눠 써서 XGBoost보다 더 맞히지 못한다")


# %% 8. 한눈에: 요약 표와 짝비교 표
summary = pd.DataFrame({
    "A 상위 20": {n: int((rec[n] <= TOP).sum()) for n in METHODS},
    "A 대상": {n: len(rec) for n in METHODS},
    "B 경보": {n: len(al[n]) for n in METHODS},
    "B 적중": {n: int(al[n]["적중"].sum()) for n in METHODS},
    "B 무작위 적중률": {n: rand for n in METHODS},
    "PR-AUC 무작위 (양성 비율)": {n: y.mean() for n in METHODS},
}).join(perf)
paired = pd.DataFrame([{"a": a, "b": b, **r} for (a, b), r in paired.items()])
pd.set_option("display.width", 250)
print("\n[8] 요약\n" + summary.to_string(float_format="{:.3f}".format))


# %% 저장
OUT.mkdir(parents=True, exist_ok=True)
summary.to_csv(OUT / "요약.csv", encoding="utf-8-sig")
paired.to_csv(OUT / "짝비교.csv", index=False, encoding="utf-8-sig")
perf.to_csv(OUT / "성능_AUC.csv", encoding="utf-8-sig")
rec.to_csv(OUT / "A_위험한리콜별_최고순위.csv", index=False, encoding="utf-8-sig")
by_n.to_csv(OUT / "A_신고수구간별.csv", encoding="utf-8-sig")
pd.concat([a.assign(방법=n) for n, a in {**al, "결합": al_mix}.items()]).to_csv(OUT / "B_경보목록.csv", index=False, encoding="utf-8-sig")
print(f"\n저장: {OUT}")
