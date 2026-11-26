"""점수화 결과(JSONL)를 한 번에 요약한다. 결과를 다른 세션 · 사람에게 붙여넣어 전달하기 좋은 형태로 출력한다.

  python -X utf8 scripts/summarize_scores.py data/interim/llm/local50_qwen3-4b.jsonl
  # 다른 점수 파일과 같은 신고끼리 비교 (예: 같은 글을 Gemini가 매긴 것)
  python -X utf8 scripts/summarize_scores.py data/interim/llm/local50_qwen3-4b.jsonl --ref data/interim/llm/demo10_g25fl.jsonl
  # 읽고 매긴 임시 라벨(사람 판정이 아님)과 심각도 비교
  python -X utf8 scripts/summarize_scores.py data/interim/llm/local50_qwen3-4b.jsonl --labels data/interim/read100_labels.csv

처리 속도는 레코드의 저장 시각(ts, 초 단위)에서 구한다: (마지막 − 처음) / (건수 − 1). 병렬 실행이면 '건당'이 아니라 처리량이다.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import pandas as pd


def load(path: Path) -> list[dict]:
    recs = []
    for ln in path.open(encoding="utf-8"):
        try:
            recs.append(json.loads(ln))
        except json.JSONDecodeError:
            pass
    return recs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scores", type=Path)
    ap.add_argument("--ref", type=Path, help="비교할 다른 점수 파일")
    ap.add_argument("--labels", type=Path, help="read100_labels.csv 같은 임시 라벨 (ODINO, potential_severity 열)")
    a = ap.parse_args()

    recs = load(a.scores)
    ok = [r for r in recs if r.get("parsed")]
    print(f"파일 {a.scores.name} | 기록 {len(recs):,}건 · 성공 {len(ok):,} · 실패 {len(recs) - len(ok):,}")
    print("모델:", dict(Counter(r.get("model") for r in recs)), "| 프롬프트:", dict(Counter(r.get("prompt_sha") for r in recs)))
    errs = Counter(r.get("error") for r in recs if r.get("error"))
    if errs:
        print("오류 종류:", dict(errs))
    ts = sorted(datetime.fromisoformat(r["ts"]) for r in recs if r.get("ts"))
    if len(ts) > 1:
        el = (ts[-1] - ts[0]).total_seconds()
        print(f"시간: 첫~마지막 기록 {el / 60:.1f}분 · 평균 {el / (len(ts) - 1):.1f}초/건 · 처리량 {60 * (len(ts) - 1) / max(el, 1):.1f}건/분 "
              f"(첫 건의 모델 적재 시간은 빠진다; 병렬이면 건당이 아니라 처리량)")
    if recs:
        u = [r["usage"] for r in recs if r.get("usage")]
        if u:
            print(f"토큰 평균: 입력 {sum(x.get('input', 0) for x in u) / len(u):.0f} · 출력 {sum(x.get('output', 0) for x in u) / len(u):.0f}")
    if not ok:
        return

    P = pd.DataFrame({str(r["ODINO"]): r["parsed"] for r in ok}).T
    n = len(P)
    print(f"\n[분포] 점수화 불가(unscorable) {int(P.unscorable.sum())}건")
    print("심각도:", {int(k): int(v) for k, v in P.potential_severity.value_counts().sort_index().items()},
          "| 2점 이상 %.0f%%" % (100 * (P.potential_severity >= 2).mean()))
    print("재발(recurrence):", P.recurrence.value_counts().sort_index().to_dict(), "| 구체성:", P.specificity.value_counts().sort_index().to_dict(),
          "| 주행상황:", P.driving_context.value_counts().to_dict())
    nm = P.failure_modes.map(len)
    print(f"고장 유형: 글당 평균 {nm.mean():.2f}개 · 0개 {int((nm == 0).sum())}건 · 3개 이상 {int((nm >= 3).sum())}건")
    print("유형 빈도:", Counter(m for ms in P.failure_modes for m in ms).most_common())

    def pair(name: str, ref_sev: pd.Series, ref_modes: pd.Series | None = None) -> None:
        ids = [i for i in P.index if i in ref_sev.index and pd.notna(ref_sev[i])]
        if not ids:
            print(f"\n[{name}] 겹치는 신고 없음")
            return
        x = P.loc[ids, "potential_severity"].astype(int)
        y = ref_sev[ids].astype(int)
        d = x - y
        print(f"\n[{name}] 겹침 {len(ids)}건: 심각도 정확 일치 {int((d == 0).sum())} ({(d == 0).mean():.0%}) · ±1 이내 {int((d.abs() <= 1).sum())} ({(d.abs() <= 1).mean():.0%}) "
              f"· 이쪽이 더 높음 {int((d > 0).sum())} · 더 낮음 {int((d < 0).sum())} · 2점 이상 여부 일치 {((x >= 2) == (y >= 2)).mean():.0%}")
        print("  혼동표(행=비교 대상, 열=이 파일):")
        print("  " + pd.crosstab(y, x).to_string().replace("\n", "\n  "))
        if ref_modes is not None:
            same = sum(set(P.loc[i, "failure_modes"]) == set(ref_modes[i]) for i in ids)
            print(f"  고장 유형 집합 완전 일치 {same}/{len(ids)}")

    if a.ref:
        R = pd.DataFrame({str(r["ODINO"]): r["parsed"] for r in load(a.ref) if r.get("parsed")}).T
        pair(f"{a.ref.name}와 비교", R.potential_severity, R.failure_modes)
    if a.labels:
        L = pd.read_csv(a.labels, dtype={"ODINO": str}).set_index("ODINO")
        pair(f"임시 라벨 {a.labels.name}과 비교 — 사람 판정이 아님", pd.to_numeric(L.potential_severity, errors="coerce"))


if __name__ == "__main__":
    main()
