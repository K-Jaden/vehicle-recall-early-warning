"""평가 48건 가운데 두 번째 라벨러(B)도 매긴 29건에서 A, B, LLM 을 서로 비교한다.

실행: python -X utf8 scripts/compare_pilot_second_labeler.py --scores data/interim/llm/pilot48_g25fl_v0.7.jsonl

- 방법은 B 라벨이 생기기 전에 configs/freeze/pilot48_v0.7.yaml 의 second_labeler 에 적은 것이다.
- 집계 값은 reports/pilot29-second-labeler.md 에, 글별 값은 git 에서 빠지는 data/interim 에만 쓴다.
- B 는 정답이 아니다. 48건의 주 결과는 이 스크립트가 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
from pathlib import Path

import numpy as np
import yaml

from evaluate_pilot48 import B, FREEZE, METRICS, ROOT, SEED, confusion, load_labels, load_scores, table, with_ci

REPORT = ROOT / "reports/pilot29-second-labeler.md"
DETAIL = ROOT / "data/interim/labeling/pilot29_three_way.csv"
UNSC = "점수 불가"
MEAN_KEY = "평균 차이 (LLM - 사람)"


def human_value(row: dict):
    return UNSC if row["unscorable"] == "1" else int(row["potential_severity"])


def llm_value(score: dict):
    return UNSC if score["unscorable"] else int(score["potential_severity"])


def arrays(ids: list[str], x: dict, y: dict) -> tuple[np.ndarray, np.ndarray]:
    both = [i for i in ids if x[i] != UNSC and y[i] != UNSC]
    return np.array([x[i] for i in both], dtype=int), np.array([y[i] for i in both], dtype=int)


def pair_section(title: str, xname: str, yname: str, ids: list[str], x: dict, y: dict) -> list[str]:
    u = confusion(np.array([int(x[i] == UNSC) for i in ids]), np.array([int(y[i] == UNSC) for i in ids]), 2)
    corner = f"{xname} \\ {yname}"
    out = [f"## {title}", "", f"### {UNSC} ({len(ids)}건)", ""]
    out += table([corner, "점수 가능", UNSC], [["점수 가능", *u[0]], [UNSC, *u[1]]])
    h, m = arrays(ids, x, y)
    res = with_ci(h, m)
    out += ["", f"### 심각도 (둘 다 점수 가능으로 본 {len(h)}건)", ""]
    out += table(["지표", "값", "bootstrap 95% 구간"],
                 [[f"평균 차이 ({yname} - {xname})" if n == MEAN_KEY else n, f"{v:.2f}", f"{lo:.2f} ~ {hi:.2f}"]
                  for n, (v, lo, hi) in res.items()])
    b = confusion((h >= 2).astype(int), (m >= 2).astype(int), 2)
    out += ["", "2점 이상 여부", ""]
    out += table([corner, "0~1점", "2~3점"], [["0~1점", *b[0]], ["2~3점", *b[1]]])
    c = confusion(h, m, 4)
    out += ["", "심각도 혼동표", ""]
    out += table([corner, "0", "1", "2", "3"], [[k, *c[k]] for k in range(4)])
    return out + [""]


def sides(ids: list[str], a: dict, b: dict, llm: dict) -> list[str]:
    scored = [i for i in ids if a[i] != UNSC and llm[i] != UNSC]
    boundary = [i for i in scored if (a[i] >= 2) != (llm[i] >= 2)]
    differ = [i for i in scored if a[i] != llm[i]]

    def count(group: list[str], same) -> list[int]:
        with_a = sum(b[i] != UNSC and same(b[i], a[i]) for i in group)
        with_llm = sum(b[i] != UNSC and same(b[i], llm[i]) for i in group)
        return [len(group), with_a, with_llm, len(group) - with_a - with_llm, sum(b[i] == UNSC for i in group)]

    out = ["## A 와 LLM 이 갈린 글에서 B 는 어느 쪽인가", ""]
    out += table(["대상", "건수", "B = A 쪽", "B = LLM 쪽", "둘 다 아님", f"(그중 B {UNSC})"], [
        ["2점 경계에서 갈린 글 (2점 이상 여부로 판정)", *count(boundary, lambda v, r: (v >= 2) == (r >= 2))],
        ["심각도 점수가 다른 글 (같은 점수로 판정)", *count(differ, lambda v, r: v == r)]])
    neither = [i for i in differ if b[i] != UNSC and b[i] not in (a[i], llm[i])]
    if neither:
        between = sum(min(a[i], llm[i]) < b[i] < max(a[i], llm[i]) for i in neither)
        out += ["", f"참고(사전에 적지 않은 값): 점수가 다른 글에서 '둘 다 아님'이면서 B 가 점수를 준 {len(neither)}건 중 A 와 LLM 사이의 점수는 {between}건이다."]
    other = [i for i in ids if (a[i] == UNSC) != (llm[i] == UNSC)]
    if other:
        with_a = sum((b[i] == UNSC) == (a[i] == UNSC) for i in other)
        out += ["", f"참고(사전에 적지 않은 값): A 와 LLM 이 점수 불가 여부에서 갈린 {len(other)}건 중 B 는 A 쪽 {with_a}건, LLM 쪽 {len(other) - with_a}건이다."]
    return out + [""]


def common_section(ids: list[str], a: dict, b: dict, llm: dict) -> list[str]:
    common = [i for i in ids if UNSC not in (a[i], b[i], llm[i])]
    body = []
    for name, x, y in (("A 대 B", a, b), ("B 대 LLM", b, llm), ("A 대 LLM", a, llm)):
        h, m = arrays(common, x, y)
        body.append([name] + [f"{f(h, m):.2f}" for n, f in METRICS.items() if n != MEAN_KEY])
    out = [f"## 참고(사전에 적지 않은 값): 셋 다 점수를 준 같은 {len(common)}건", "",
           "위의 세 비교는 점수 불가로 빠지는 글이 서로 달라 건수가 다르다. 같은 글끼리 놓으면 아래와 같다(구간은 내지 않았다).", ""]
    out += table(["비교"] + [n for n in METRICS if n != MEAN_KEY], body)
    shares = []
    for name, x in (("A", a), ("B", b), ("LLM", llm)):
        v = np.array([x[i] for i in common], dtype=int)
        shares.append([name, f"{v.mean():.2f}", int((v >= 2).sum()), *[int((v == k).sum()) for k in range(4)]])
    out += ["", "점수 분포", ""]
    out += table(["매긴 쪽", "평균", "2점 이상", "0점", "1점", "2점", "3점"], shares)
    above = sum(llm[i] > max(a[i], b[i]) for i in common)
    below = sum(llm[i] < min(a[i], b[i]) for i in common)
    low = [i for i in common if a[i] < 2 and b[i] < 2]
    high = [i for i in common if a[i] >= 2 and b[i] >= 2]
    out += ["", f"- LLM 이 두 사람보다 높게 준 글은 {above}건, 두 사람보다 낮게 준 글은 {below}건이다.",
            f"- 두 사람 모두 0~1점인 {len(low)}건 중 LLM 이 2점 이상을 준 글은 {sum(llm[i] >= 2 for i in low)}건이다.",
            f"- 두 사람 모두 2점 이상인 {len(high)}건 중 LLM 이 0~1점을 준 글은 {sum(llm[i] < 2 for i in high)}건이다."]
    return out + [""]


def recheck_section(ids: list[str], a_first: dict, a: dict, b: dict) -> list[str]:
    changed = [i for i in ids if a_first[i] == UNSC and a[i] != UNSC]
    unsc = [i for i in changed if b[i] == UNSC]
    scored = [i for i in changed if b[i] != UNSC]
    b_unsc = [i for i in ids if b[i] == UNSC]
    same_v1 = sum((a_first[i] == UNSC) == (b[i] == UNSC) for i in ids)
    same_v2 = sum((a[i] == UNSC) == (b[i] == UNSC) for i in ids)
    return ["## 참고(사전에 적지 않은 값): A 가 다시 본 글에서 B 의 판단", "",
            "A 의 두 번째 판은, 첫 판의 처리가 기준과 다르다고 Claude 가 알린 뒤 A 가 점수 불가 글을 다시 본 것이다. 그 영향을 확인한다.", "",
            f"- A 가 점수 불가에서 점수 가능으로 바꾼 글 가운데 29건에 든 것은 {len(changed)}건이다. B 는 그중 {len(scored)}건에 점수를 줬고 {len(unsc)}건은 점수 불가로 봤다.",
            f"- B 가 점수 불가로 본 {len(b_unsc)}건 중 A 가 이렇게 바꾼 글은 {len(set(b_unsc) & set(changed))}건이다.",
            f"- 둘 다 점수를 준 {len(scored)}건에서 같은 점수는 {sum(a[i] == b[i] for i in scored)}건, 2점 이상 여부가 같은 것은 {sum((a[i] >= 2) == (b[i] >= 2) for i in scored)}건이다.",
            f"- 점수 불가 여부가 B 와 같은 글: A 첫 판 {same_v1} / {len(ids)}건, A 두 번째 판 {same_v2} / {len(ids)}건.", ""]


def pace_section(freeze: dict) -> list[str]:
    body = []
    for name, key in (("A 첫 판", freeze["labels_first"]), ("B", freeze["second_labeler"]["received"])):
        rows = json.loads((ROOT / key["json"]).read_text(encoding="utf-8"))
        ends = sorted(r["updatedAt"] for r in rows)
        gaps = [(y - x) / 1000 for x, y in zip(ends, ends[1:])]
        body.append([name, len(rows), f"{statistics.median(gaps):.0f}초", f"{sum(g < 15 for g in gaps)} / {len(gaps)}"])
    out = ["## 참고(사전에 적지 않은 값): 매긴 속도", "",
           "글마다 마지막으로 저장한 시각의 간격이다. 읽은 시간을 직접 잰 값이 아니고, 다시 고친 글이 있으면 흔들린다. 속도만으로 라벨의 질은 알 수 없다.", ""]
    out += table(["라벨", "글 수", "저장 간격 중앙값", "15초 미만 간격"], body)
    return out + [""]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", type=Path, required=True)
    args = ap.parse_args()
    freeze = yaml.safe_load(FREEZE.read_text(encoding="utf-8"))
    scores, versions = load_scores(args.scores, freeze)
    a_rows = {r["ODINO"]: r for r in load_labels(freeze, "labels_second")}
    b_list = load_labels(freeze["second_labeler"], "received")
    b_rows = {r["ODINO"]: r for r in b_list}
    ids = [r["ODINO"] for r in b_list]
    assert len(ids) == 29 and set(ids) <= set(a_rows), "B 의 글이 평가 48건 안에 있지 않다"
    a = {i: human_value(a_rows[i]) for i in ids}
    b = {i: human_value(b_rows[i]) for i in ids}
    llm = {i: llm_value(scores[i]) for i in ids}

    lines = ["# 29건: 라벨러 A, 라벨러 B, LLM (v0.7)", "",
             f"- 모델 {freeze['scoring']['model']} (응답의 model_version: {', '.join(sorted(map(str, versions)))}), 프롬프트 해시 {freeze['scoring']['sha256_12']['prompt']}",
             "- 방법은 B 라벨이 생기기 전에 `configs/freeze/pilot48_v0.7.yaml` 의 `second_labeler` 에 적었다. LLM 대 A 의 불일치를 본 뒤에 추가한 분석이다.",
             "- B 는 정답이 아니다. 48건의 주 결과(`reports/pilot48-v0.7-eval.md`)는 바꾸지 않는다.",
             "- A 는 A 라벨의 두 번째 판이다. B 가 혼자, A 라벨과 LLM 결과를 모른 채 매겼다는 것은 점수화 담당자의 확인에 근거한다. 서버 기록에는 작성자가 남지 않는다.",
             f"- 만든 스크립트: `scripts/compare_pilot_second_labeler.py` (bootstrap {B:,}회, seed {SEED})", ""]
    lines += pair_section("A 대 B (사람끼리)", "A", "B", ids, a, b)
    lines += pair_section("B 대 LLM", "B", "LLM", ids, b, llm)
    lines += pair_section("참고: 같은 29건의 A 대 LLM", "A", "LLM", ids, a, llm)
    lines += sides(ids, a, b, llm)
    lines += common_section(ids, a, b, llm)
    first_rows = {r["ODINO"]: r for r in load_labels(freeze, "labels_first")}
    lines += recheck_section(ids, {i: human_value(first_rows[i]) for i in ids}, a, b)
    lines += pace_section(freeze)
    REPORT.write_text("\n".join(lines), encoding="utf-8")

    with DETAIL.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seq_B", "seq_A", "ODINO", "A", "B", "LLM"])
        for i in ids:
            w.writerow([b_rows[i]["seq"], a_rows[i]["seq"], i, a[i], b[i], llm[i]])
    print(REPORT.read_text(encoding="utf-8"))
    print(f"글별 값: {DETAIL}")


if __name__ == "__main__":
    main()
