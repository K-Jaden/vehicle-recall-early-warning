"""점수화 결과(JSONL) → 신고 단위 점수표 + (브랜드 x 차종 x 연식 x 부품군 x 기간) 집계 특성.

사용:
    python -X utf8 scripts/build_llm_features.py --scores data/interim/llm/full_g25fl_v0.1.jsonl --tag g25fl_v0.1

출력 (data/processed):
    llm_scores_<tag>.csv               신고 1건당 1행: 점수 항목 + 신고 속성 (유니코드 BOM, Excel 호환)
    llm_features_<tag>_quarterly.csv   단위 x 분기 집계. 팀원 전처리의 n_cmpl(분기별 신고 수)과 같은 틀
    llm_features_<tag>_monthly.csv     단위 x 월 집계 + 직전 3개월 대비 증가. 롤링 창 길이가 정해지면 이쪽에서 다시 합친다

주의
- 임시(provisional) 코드북 점수다. 파일의 prompt_sha · model 열로 어떤 버전인지 추적한다.
- 부품은 팀 "대분류"(부품군)로 맞춘다. 표는 configs/component_groups.yaml (팀원 전처리 5장).
  전부 제외 목록인 신고는 점수화에서 빠지고(U3) 집계에도 들어가지 않는다.
- 신고 하나가 부품군 여러 개에 걸리면 부품군마다 한 번씩 센다. 같은 부품군에 부품 여러 개가 걸려도 한 번만 센다
  (팀원 전처리 6장의 ID 기준 중복 제거와 같다). 그래서 share_* 는 항상 0~1이다.
- 이 표는 "그 기간에 신고가 1건 이상 있는 단위"만 가진다. 행 틀(신고 없는 기간도 행으로 둘지)은 팀에서 정하는 중이므로,
  팀원 틀에 left join 한 뒤 건수 열은 0, 비율 열은 결측으로 채운다. 지연(lag) 특성은 합친 뒤에 틀 위에서 만든다.
- 리콜 이후 신고 제외(T2)와 첫 리콜만 쓰기는 라벨 생성 단계에서 적용한다 (이 스크립트는 하지 않는다).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.component_groups import ComponentGroups  # noqa: E402

MODES = ["fire_smoke", "propulsion_loss", "engine_damage", "transmission_drivetrain", "braking", "steering",
         "electrical_12v", "hv_battery_charging", "airbag_restraint", "unintended_accel_shift", "other"]
UNIT = ["MAKETXT", "MODELTXT", "YEARTXT", "part_group"]


def load_scores(path: Path) -> pd.DataFrame:
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            p = r.get("parsed")
            if p is None:
                continue
            rows.append({"ODINO": r["ODINO"], "provider": r.get("provider", "anthropic"), "model": r["model"],
                         "model_version": r.get("model_version"), "prompt_sha": r["prompt_sha"],
                         "unscorable": p["unscorable"], "potential_severity": p["potential_severity"],
                         "recurrence": p["recurrence"], "specificity": p["specificity"], "driving_context": p["driving_context"],
                         "failure_modes": "|".join(p["failure_modes"]),
                         "severity_quote": p["evidence"]["severity_quote"], "recurrence_quote": p["evidence"]["recurrence_quote"]})
    df = pd.DataFrame(rows)
    return df.drop_duplicates("ODINO", keep="last")


def aggregate(long: pd.DataFrame, period: str) -> pd.DataFrame:
    """(신고, 부품군) 한 쌍이 한 행인 표 → 단위 x 기간 집계. long 에는 (ODINO, part_group) 중복이 없어야 한다."""
    keys = UNIT + [period]
    g = long.groupby(keys)
    agg = g.agg(n_complaints=("ODINO", "size"), n_scored=("is_scorable", "sum"), n_unscorable=("is_unscorable", "sum"),
                n_sev_ge2=("sev_ge2", "sum"), n_sev3=("sev_eq3", "sum"),
                n_recurrence=("recurrence_n", "sum"), sum_specificity=("specificity_n", "sum"),
                **{f"n_mode_{m}": (f"mode_{m}", "sum") for m in MODES}).reset_index()
    agg["n_unscored"] = agg["n_complaints"] - agg["n_scored"] - agg["n_unscorable"]
    den = agg["n_scored"].where(agg["n_scored"] > 0)  # 점수 있는 신고가 0건이면 비율은 결측 (0이 아니다)
    agg["share_sev_ge2"] = agg["n_sev_ge2"] / den
    agg["share_recurrence"] = agg["n_recurrence"] / den
    agg["mean_specificity"] = agg["sum_specificity"] / den
    return agg.drop(columns=["sum_specificity"])


def add_monthly_growth(agg: pd.DataFrame) -> pd.DataFrame:
    """직전 3개월 대비 증가 (월 인덱스 기준, 신고 없는 달은 0). 단위마다 첫 신고~마지막 신고 사이를 이어서 본다."""
    out = []
    for _, g in agg.groupby(UNIT):
        p = pd.PeriodIndex(g["month"], freq="M")
        h = g.set_index(p).reindex(pd.period_range(p.min(), p.max(), freq="M"))
        h["n_sev_ge2"] = h["n_sev_ge2"].fillna(0)
        h["sev_ge2_last3"] = h["n_sev_ge2"].rolling(3, min_periods=1).sum()
        h["sev_ge2_prev3"] = h["n_sev_ge2"].shift(3).rolling(3, min_periods=1).sum().fillna(0)
        h["sev_ge2_growth3"] = h["sev_ge2_last3"] - h["sev_ge2_prev3"]
        for c in UNIT:
            h[c] = g[c].iloc[0]
        h["month"] = h.index.strftime("%Y%m")
        out.append(h.reset_index(drop=True)[UNIT + ["month", "sev_ge2_last3", "sev_ge2_prev3", "sev_ge2_growth3"]])
    growth = pd.concat(out) if out else pd.DataFrame(columns=UNIT + ["month"])
    return agg.merge(growth, on=UNIT + ["month"], how="left")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", required=True, type=Path)
    ap.add_argument("--prepared", type=Path, default=ROOT / "data/interim/complaints_prepared.parquet")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data/processed")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    sc = load_scores(args.scores)
    meta = pd.read_parquet(args.prepared, columns=["ODINO", "MAKETXT", "MODELTXT", "YEARTXT", "LDATE", "comp_list", "part_groups", "CRASH", "FIRE",
                                                    "INJURED", "DEATHS", "mentions_recall", "style_operator_summary", "score_eligible"])
    df = meta.merge(sc, on="ODINO", how="left")
    df["scored"] = df["potential_severity"].notna()
    df["month"] = df["LDATE"].str[:6]
    df["quarter"] = pd.PeriodIndex(df["month"], freq="M").asfreq("Q").astype(str)  # 예: 2021Q3 (달력 분기)
    df["is_ev_model"] = df["MODELTXT"].fillna("").str.contains(r"IONIQ|EV6|EV9|EV3|EV5|GV60|ELECTRIFIED|KONA ELECTRIC|NIRO EV|SOUL EV", regex=True)
    cols = ["ODINO", "MAKETXT", "MODELTXT", "YEARTXT", "LDATE", "month", "quarter", "comp_list", "part_groups", "score_eligible", "scored",
            "provider", "model", "model_version", "prompt_sha", "unscorable", "potential_severity", "failure_modes", "recurrence",
            "specificity", "driving_context", "mentions_recall", "style_operator_summary", "is_ev_model", "severity_quote", "recurrence_quote"]
    df[cols].to_csv(args.out_dir / f"llm_scores_{args.tag}.csv", index=False, encoding="utf-8-sig")

    # (신고, 부품군) 한 쌍 = 한 행. part_groups 는 이미 신고 안에서 중복이 없다.
    df["unscorable"] = df["unscorable"].astype("boolean")  # 점수가 없는 신고는 결측으로 둔다
    df["scorable"] = (df["scored"] & (df["unscorable"] == False)).astype(bool)  # noqa: E712  결측은 False
    df["is_scorable"] = df["scorable"].astype(int)
    df["is_unscorable"] = (df["scored"] & (df["unscorable"] == True)).astype(int)  # noqa: E712
    df["sev_ge2"] = (df["scorable"] & (df["potential_severity"] >= 2)).astype(int)
    df["sev_eq3"] = (df["scorable"] & (df["potential_severity"] == 3)).astype(int)
    df["recurrence_n"] = df["recurrence"].where(df["scorable"], 0).fillna(0).astype(int)
    df["specificity_n"] = df["specificity"].where(df["scorable"], 0).fillna(0)
    modes = df["failure_modes"].fillna("").str.split("|")
    for m in MODES:
        df[f"mode_{m}"] = (modes.apply(lambda L: m in L) & df["scorable"]).astype(int)

    long = df[df["part_groups"] != ""].copy()
    long["part_group"] = long["part_groups"].str.split("|")
    long = long.explode("part_group")
    assert not long.duplicated(["ODINO", "part_group"]).any(), "(ODINO, 부품군) 중복이 남아 있다"

    q = aggregate(long, "quarter")
    m = add_monthly_growth(aggregate(long, "month"))
    for name, t in (("quarterly", q), ("monthly", m)):
        assert (t["n_scored"] + t["n_unscorable"] + t["n_unscored"] == t["n_complaints"]).all(), f"{name}: 건수 합이 안 맞는다"
        assert t["share_sev_ge2"].dropna().between(0, 1).all(), f"{name}: share_sev_ge2 가 0~1을 벗어난다"
        t.to_csv(args.out_dir / f"llm_features_{args.tag}_{name}.csv", index=False, encoding="utf-8-sig")

    n_el = int(df["score_eligible"].sum())
    print(f"점수 {int(df['scored'].sum()):,}건 / 대상 {n_el:,}건 · unscorable {int(df['is_unscorable'].sum()):,}")
    print("potential_severity 분포:\n" + df["potential_severity"].value_counts(dropna=True).sort_index().to_string())
    print(f"부품군에 속하는 신고 {df['part_groups'].ne('').sum():,}건 -> (신고, 부품군) 쌍 {len(long):,}")
    print(f"집계 행: 분기 {len(q):,} · 월 {len(m):,}  (브랜드 x 차종 x 연식 x 부품군 x 기간, 신고가 1건 이상 있는 기간만)")
    print(f"신고 전체 대비 점수 확보율(쌍 기준): {(long['is_scorable'] + long['is_unscorable']).mean():.1%}")


if __name__ == "__main__":
    main()
