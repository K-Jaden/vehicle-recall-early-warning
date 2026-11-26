"""두 점수 파일(같은 글을 다른 프롬프트 · 모델로 돌린 결과)에서 심각도가 달라진 글을 골라 사람이 읽을 수 있게 보여 준다.

라운드마다 "프롬프트를 바꿨더니 현실 글에서 무엇이 달라졌나"를 확인하는 용도다. 평균 일치율만 보면 좋아진 건과 나빠진 건이 상쇄돼 보이지 않는다.

  python -X utf8 scripts/diff_scores.py data/interim/llm/dev93_<모델>_v0.1.jsonl data/interim/llm/dev93_<모델>_v0.2.jsonl --csv data/interim/llm/diff_v0.1_v0.2.csv
  python -X utf8 scripts/diff_scores.py 옛.jsonl 새.jsonl --labels data/interim/read100_labels.csv

CSV의 '판정' 열에 읽은 사람이 개선 / 악화 / 무관 중 하나를 적는다(글만 보고. 점수와 임시 라벨은 가려서 읽는 쪽이 낫다).
임시 라벨(read100_labels.csv)은 사람 판정이 아니라 Claude가 읽고 붙인 것이라, 정답이 아니라 '의견이 갈리는 글을 찾는 단서'로만 쓴다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def load(path: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for ln in path.open(encoding="utf-8"):
        try:
            r = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if r.get("parsed"):
            out[str(r["ODINO"])] = r
    return out


def sev(r: dict) -> int | None:
    p = r["parsed"]
    return None if p["unscorable"] else p["potential_severity"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("old", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--labels", type=Path, help="임시 라벨 CSV (ODINO, potential_severity)")
    ap.add_argument("--input", type=Path, default=ROOT / "data/interim/complaints_prepared.parquet")
    ap.add_argument("--csv", type=Path, help="사람이 판정할 표를 저장")
    ap.add_argument("--width", type=int, default=220, help="화면에 보여 줄 글 길이")
    a = ap.parse_args()

    old, new = load(a.old), load(a.new)
    ids = sorted(set(old) & set(new))
    text = pd.read_parquet(a.input, columns=["ODINO", "text_masked"]).astype({"ODINO": str}).set_index("ODINO")["text_masked"]
    lab = None
    if a.labels:
        lab = pd.read_csv(a.labels, dtype={"ODINO": str}).set_index("ODINO")["potential_severity"]

    rows = []
    for i in ids:
        so, sn = sev(old[i]), sev(new[i])
        if so != sn:
            rows.append({"ODINO": i, "옛": so, "새": sn, "임시라벨": (lab.get(i) if lab is not None else None), "text_masked": text.get(i, "")})
    flip = [r for r in rows if r["옛"] is None or r["새"] is None]  # 점수화 불가 <-> 가능이 바뀐 글은 높아짐 · 낮아짐에서 뺀다
    both = [r for r in rows if r["옛"] is not None and r["새"] is not None]
    up = sum(1 for r in both if r["새"] > r["옛"])
    cross = sum(1 for r in both if (r["새"] >= 2) != (r["옛"] >= 2))
    print(f"겹치는 신고 {len(ids)}건 중 심각도가 달라진 글 {len(both)}건 (높아짐 {up} · 낮아짐 {len(both) - up}), 2점 이상 경계를 넘나든 글 {cross}건, "
          f"점수화 불가 여부가 바뀐 글 {len(flip)}건")
    print(f"옛 {a.old.name} 프롬프트 {set(r.get('prompt_sha') for r in old.values())} / 새 {a.new.name} 프롬프트 {set(r.get('prompt_sha') for r in new.values())}")
    name = lambda s: "불가" if s is None else s  # noqa: E731
    for r in rows:
        t = str(r["text_masked"]).replace("\n", " ")
        print(f"\n{r['ODINO']}  {name(r['옛'])} → {name(r['새'])}" + (f"  (임시 라벨 {r['임시라벨']})" if r["임시라벨"] is not None and pd.notna(r["임시라벨"]) else ""))
        print(f"  {t[:a.width]}{'…' if len(t) > a.width else ''}")
    if a.csv:
        df = pd.DataFrame(rows).assign(판정="", 메모="")
        a.csv.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(a.csv, index=False, encoding="utf-8-sig")
        print(f"\n사람 판정용 표 저장: {a.csv}  (판정 열: 개선 / 악화 / 무관)")


if __name__ == "__main__":
    main()
