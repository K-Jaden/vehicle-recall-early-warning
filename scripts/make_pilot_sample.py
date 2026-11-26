"""파일럿 표본 200건 (개발 50 / 검증 150) 층화 추출 + 사람 라벨링 시트 생성.

- 층(stratum)별 할당량을 채우고 나머지는 무작위로 채운다. 한 신고는 한 번만 뽑는다.
- 개발셋 50건 중 30건은 2명이 겹쳐 라벨한다 (double_label). 사람 간 일치도(가중 κ)를 먼저 구하고 코드북을 고친다.
- 라벨러는 LLM과 같은 입력(마스킹된 글)을 본다.

출력 (data/interim): pilot_sample.csv, pilot_labeling_sheet.csv (Excel용 utf-8-sig)
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, default=ROOT / "data/interim/complaints_prepared.parquet")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data/interim")
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    u = pd.read_parquet(args.input)
    u = u[u["score_eligible"]].copy()
    low = u["text_clean"].str.lower()
    year = u["LDATE"].str[:4].astype(int)
    ev_model = u["MODELTXT"].fillna("").str.contains(r"IONIQ|EV6|EV9|EV3|EV5|GV60|ELECTRIFIED|KONA ELECTRIC|NIRO EV|SOUL EV", regex=True)

    strata = {
        "fire_flag": (u["FIRE"] == "Y", 20),
        "crash_flag": (u["CRASH"] == "Y", 15),
        "power_loss_text": (low.str.contains(r"stall|shut off|shut down|shuts off|lost power|loss of power|lose power", regex=True), 20),
        "brake_steer_text": (low.str.contains(r"brake|steering", regex=True), 20),
        "ev_or_charging": (ev_model | low.str.contains(r"high[- ]voltage|charging port|charging system|fast charg|\bev\b|electric vehicle", regex=True), 20),
        "operator_summary": (u["style_operator_summary"], 25),
        "mentions_recall": (u["mentions_recall"], 15),
        "short_text": (u["n_chars"] < 100, 15),
        "pre_2021": (year < 2021, 20),
    }
    rng = np.random.default_rng(args.seed)
    chosen: dict[str, str] = {}
    for name, (mask, quota) in strata.items():
        pool = u.loc[mask & ~u["ODINO"].isin(chosen)].index.to_numpy()
        pick = rng.choice(pool, size=min(quota, len(pool)), replace=False)
        for i in pick:
            chosen[u.at[i, "ODINO"]] = name
    rest = args.n - len(chosen)
    if rest > 0:
        pool = u.loc[~u["ODINO"].isin(chosen)].index.to_numpy()
        for i in rng.choice(pool, size=rest, replace=False):
            chosen[u.at[i, "ODINO"]] = "random"
    s = u[u["ODINO"].isin(chosen)].copy()
    s["stratum"] = s["ODINO"].map(chosen)

    # 개발 50 / 검증 150: 층마다 비율을 맞춘다
    s["split"] = "val"
    for name, grp in s.groupby("stratum"):
        k = int(round(len(grp) * 50 / len(s)))
        s.loc[rng.permutation(grp.index.to_numpy())[:k], "split"] = "dev"
    # 정확히 50개로 보정
    diff = (s["split"] == "dev").sum() - 50
    if diff > 0:
        s.loc[rng.choice(s.index[s["split"] == "dev"], size=diff, replace=False), "split"] = "val"
    elif diff < 0:
        s.loc[rng.choice(s.index[s["split"] == "val"], size=-diff, replace=False), "split"] = "dev"
    s["double_label"] = False
    dev_idx = s.index[s["split"] == "dev"].to_numpy()
    s.loc[rng.choice(dev_idx, size=min(30, len(dev_idx)), replace=False), "double_label"] = True

    s = s.sort_values(["split", "ODINO"]).reset_index(drop=True)
    s[["ODINO", "split", "double_label", "stratum", "MODELTXT", "YEARTXT", "LDATE", "COMPDESC", "n_chars"]].to_csv(
        args.out_dir / "pilot_sample.csv", index=False, encoding="utf-8-sig")

    sheet = s[["ODINO", "split", "double_label", "text_masked"]].copy()
    sheet.insert(2, "labeler_A", "")
    for c in ["unscorable(0/1)", "potential_severity(0-3)", "failure_modes(쉼표 구분)", "recurrence(0/1)", "specificity(0-2)", "driving_context", "메모"]:
        sheet[c] = ""
    sheet.to_csv(args.out_dir / "pilot_labeling_sheet.csv", index=False, encoding="utf-8-sig")

    print(s["split"].value_counts().to_string())
    print(s.groupby(["split", "stratum"]).size().unstack(0).fillna(0).astype(int).to_string())
    print("double_label:", int(s["double_label"].sum()), "(dev 중)")


if __name__ == "__main__":
    main()
