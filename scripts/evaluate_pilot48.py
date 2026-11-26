"""개발 48건의 사람 라벨과 LLM 점수를 동결 기록(configs/freeze/pilot48_v0.7.yaml)에 적은 지표로 비교한다.

실행: python -X utf8 scripts/evaluate_pilot48.py --scores data/interim/llm/pilot48_g25fl_v0.7.jsonl

- 라벨 파일과 점수 결과가 동결 기록과 다르면 멈춘다.
- 집계 값은 reports/pilot48-v0.7-eval.md 에 쓴다. 글별 점수는 git 에서 빠지는 data/interim 에만 쓴다
  (아직 안 매긴 두 번째 라벨러가 LLM 점수를 보지 않게).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
FREEZE = ROOT / "configs/freeze/pilot48_v0.7.yaml"
REPORT = ROOT / "reports/pilot48-v0.7-eval.md"
DETAIL = ROOT / "data/interim/labeling/pilot48_v0.7_disagreements.csv"
B, SEED = 10_000, 42


def confusion(h: np.ndarray, m: np.ndarray, k: int) -> np.ndarray:
    c = np.zeros((k, k), dtype=int)
    np.add.at(c, (h, m), 1)
    return c


def kappa(h: np.ndarray, m: np.ndarray, k: int, quadratic: bool = False) -> float:
    o = confusion(h, m, k) / len(h)
    e = np.outer(o.sum(1), o.sum(0))
    i, j = np.indices((k, k))
    w = (i - j) ** 2 if quadratic else (i != j).astype(int)
    denom = (w * e).sum()
    return float("nan") if denom == 0 else float(1 - (w * o).sum() / denom)


METRICS = {
    "2점 이상 여부 일치율": lambda h, m: float(((h >= 2) == (m >= 2)).mean()),
    "2점 이상 여부 Cohen kappa": lambda h, m: kappa((h >= 2).astype(int), (m >= 2).astype(int), 2),
    "심각도 QWK": lambda h, m: kappa(h, m, 4, quadratic=True),
    "심각도 정확 일치": lambda h, m: float((h == m).mean()),
    "심각도 MAE": lambda h, m: float(np.abs(m - h).mean()),
    "평균 차이 (LLM - 사람)": lambda h, m: float((m - h).mean()),
}


def with_ci(h: np.ndarray, m: np.ndarray) -> dict:
    rng = np.random.default_rng(SEED)
    picks = rng.integers(0, len(h), size=(B, len(h)))
    out = {}
    for name, f in METRICS.items():
        boot = np.array([f(h[p], m[p]) for p in picks])
        ok = boot[~np.isnan(boot)]
        lo, hi = np.percentile(ok, [2.5, 97.5])
        out[name] = (f(h, m), float(lo), float(hi))
    return out


def load_labels(freeze: dict, key: str) -> list[dict]:
    path = ROOT / freeze[key]["csv"]
    got = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    assert got == freeze[key]["csv_sha256_12"], f"{path.name} 이 동결 때와 다르다 ({got})"
    return list(csv.DictReader(path.open(encoding="utf-8-sig")))


def load_scores(path: Path, freeze: dict) -> tuple[dict, set]:
    scores, versions = {}, set()
    for line in path.open(encoding="utf-8"):
        r = json.loads(line)
        assert r["prompt_sha"] == freeze["scoring"]["sha256_12"]["prompt"], "프롬프트 해시가 동결 기록과 다르다"
        assert r["model"] == freeze["scoring"]["model"], "모델이 동결 기록과 다르다"
        if r.get("parsed") is None:
            continue
        assert str(r["ODINO"]) not in scores, f"성공한 결과가 두 번 있다: {r['ODINO']}"
        scores[str(r["ODINO"])] = r["parsed"]
        versions.add(r.get("model_version"))
    assert set(scores) == set(freeze["evaluation_set"]["odino"]), "채점한 글이 평가 대상 48건과 다르다"
    return scores, versions


def pairs(rows: list[dict], scores: dict) -> tuple[np.ndarray, np.ndarray]:
    both = [r for r in rows if r["unscorable"] == "0" and not scores[r["ODINO"]]["unscorable"]]
    h = np.array([int(r["potential_severity"]) for r in both], dtype=int)
    m = np.array([int(scores[r["ODINO"]]["potential_severity"]) for r in both], dtype=int)
    return h, m


def table(head: list[str], body: list[list]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(str, r)) + " |" for r in body]


def section(title: str, rows: list[dict], scores: dict) -> list[str]:
    u = confusion(np.array([int(r["unscorable"]) for r in rows]),
                  np.array([int(scores[r["ODINO"]]["unscorable"]) for r in rows]), 2)
    h, m = pairs(rows, scores)
    res = with_ci(h, m)
    out = [f"## {title}", "", "### 점수 불가 (48건)", ""]
    out += table(["사람 \\ LLM", "점수 가능", "점수 불가"], [["점수 가능", *u[0]], ["점수 불가", *u[1]]])
    out += ["", f"### 심각도 (둘 다 점수 가능으로 본 {len(h)}건)", ""]
    out += table(["지표", "값", "bootstrap 95% 구간"], [[n, f"{v:.2f}", f"{lo:.2f} ~ {hi:.2f}"] for n, (v, lo, hi) in res.items()])
    b = confusion((h >= 2).astype(int), (m >= 2).astype(int), 2)
    out += ["", "2점 이상 여부", ""]
    out += table(["사람 \\ LLM", "0~1점", "2~3점"], [["0~1점", *b[0]], ["2~3점", *b[1]]])
    c = confusion(h, m, 4)
    out += ["", "심각도 혼동표", ""]
    out += table(["사람 \\ LLM", "0", "1", "2", "3"], [[i, *c[i]] for i in range(4)])
    out += ["", "### 정해 둔 부분 집합", ""]
    for name, keep in (("'글이 불분명함' 글을 뺀 값", lambda r: r["unclear"] != "1"),
                       ("메모에 ⑦을 적은 글을 뺀 값", lambda r: "⑦" not in r["memo"])):
        sub = [r for r in rows if keep(r)]
        if len(sub) == len(rows):
            out.append(f"- {name}: 해당하는 글이 없어 위 값과 같다.")
        else:
            sh, sm = pairs(sub, scores)
            out.append(f"- {name}: {len(sh)}건, " + ", ".join(f"{n} {f(sh, sm):.2f}" for n, f in METRICS.items()))
    for flag, name in (("1", "번역기를 쓴 글"), ("0", "번역기를 안 쓴 글")):
        sh, sm = pairs([r for r in rows if r["translator"] == flag], scores)
        out.append(f"- {name}(건수만): 심각도 비교 {len(sh)}건 중 정확 일치 {int((sh == sm).sum())}건, 2점 이상 여부 일치 {int(((sh >= 2) == (sm >= 2)).sum())}건.")
    major = max((h >= 2).mean(), (h < 2).mean())
    out += ["", f"참고(사전에 적지 않은 값): 모든 글을 사람 라벨에 많은 쪽으로만 답해도 2점 이상 여부 일치율은 {major:.2f} 이다.", ""]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", type=Path, required=True)
    args = ap.parse_args()
    freeze = yaml.safe_load(FREEZE.read_text(encoding="utf-8"))
    scores, versions = load_scores(args.scores, freeze)
    second, first = load_labels(freeze, "labels_second"), load_labels(freeze, "labels_first")

    lines = ["# 개발 48건: 사람 라벨 대 LLM (v0.7)", "",
             f"- 모델 {freeze['scoring']['model']} (응답의 model_version: {', '.join(sorted(map(str, versions)))}), 프롬프트 해시 {freeze['scoring']['sha256_12']['prompt']}",
             "- 설정 · 지표 · 라벨 해시: `configs/freeze/pilot48_v0.7.yaml`. 합격선은 두지 않았다. 검증 통과 여부를 말하지 않는다.",
             "- 라벨러 1명(파파고 보조 46 / 48건), 층 할당 표본이라 전체 신고의 정확도가 아니다. 고장 유형 · 맥락 · 재발 · 구체성은 사람 검증이 없다.",
             "- 주 결과는 두 번째 판이다. 첫 판은 라벨러가 기준에 없는 규칙(리콜 관련 글은 점수 불가)을 적용한 상태다.",
             f"- 만든 스크립트: `scripts/evaluate_pilot48.py` (bootstrap {B:,}회, seed {SEED})", ""]
    lines += section("주 결과: 두 번째 판 라벨", second, scores)
    lines += section("함께 보고: 첫 판 라벨", first, scores)
    REPORT.write_text("\n".join(lines), encoding="utf-8")

    with DETAIL.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seq", "ODINO", "human", "llm", "gap", "human_memo"])
        for r in second:
            s = scores[r["ODINO"]]
            human = "점수 불가" if r["unscorable"] == "1" else r["potential_severity"]
            llm = "점수 불가" if s["unscorable"] else str(s["potential_severity"])
            if human != llm:
                gap = "" if "점수 불가" in (human, llm) else int(llm) - int(human)
                w.writerow([r["seq"], r["ODINO"], human, llm, gap, r["memo"]])
    print(REPORT.read_text(encoding="utf-8"))
    print(f"어긋난 글 목록: {DETAIL}")


if __name__ == "__main__":
    main()
