"""점수화 실행 결과 점검: 성공 · 실패, 토큰 비용, 점수 분포(집계만), 근거 인용의 원문 일치율.

개별 신고의 점수 · 글 · 신고 번호는 출력하지 않는다. 결과에 파일럿 검증 글이 섞여 있기 때문이다.

사용:
    python -X utf8 scripts/check_scoring_run.py --scores data/interim/llm/full_g25fl_v0.7.jsonl
    python -X utf8 scripts/check_scoring_run.py --scores <jsonl> --head 1000   # 점수화 대상 앞 N건만

근거 인용 검사: 모델에 보낸 글(text_masked)에 인용이 그대로 들어 있는지 본다.
대소문자, 공백, 따옴표 모양만 맞추고 문장부호나 철자는 맞추지 않는다 (코드북 9절).
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import llm_scoring as L  # noqa: E402
from src.llm_backends import provider_info  # noqa: E402

QUOTES = re.compile("[\"'`‘’‚‛“”„‟]")


def norm(s: str) -> str:
    return " ".join(QUOTES.sub("", s).casefold().split())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", required=True, type=Path)
    ap.add_argument("--prepared", type=Path, default=ROOT / "data/interim/complaints_prepared.parquet")
    ap.add_argument("--text-col", default="text_masked")
    ap.add_argument("--head", type=int, help="점수화 대상 앞 N건만 점검")
    args = ap.parse_args()

    meta = pd.read_parquet(args.prepared, columns=["ODINO", "LDATE", "score_eligible", args.text_col])
    meta = meta[meta["score_eligible"]].copy()
    meta["ODINO"] = meta["ODINO"].astype(str)
    if args.head:
        meta = meta.head(args.head)
    target = set(meta["ODINO"])

    records, broken = [], 0
    with args.scores.open(encoding="utf-8") as f:
        for line in f:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                broken += 1
    records = [r for r in records if str(r["ODINO"]) in target]

    ok, errors, usage = {}, collections.defaultdict(list), collections.Counter()
    for r in records:
        o = str(r["ODINO"])
        for k, v in (r.get("usage") or {}).items():
            usage[k] += v or 0
        if r.get("parsed") is not None:
            ok[o] = r
        else:
            errors[o].append(str(r.get("error")).split(":")[0])
    failed = set(errors) - set(ok)

    print("== 실행")
    print(f"대상 {len(target):,} · 기록 {len(records):,}줄 · 성공 {len(ok):,} · 끝내 실패 {len(failed):,} · "
          f"시도 안 함 {len(target - set(ok) - failed):,} · 깨진 줄 {broken}")
    if failed:
        print("끝내 실패한 글의 마지막 오류:", dict(collections.Counter(errors[o][-1] for o in failed)))
    for key in ("prompt_sha", "model", "model_version"):
        print(f"{key}: {dict(collections.Counter(r.get(key) for r in ok.values()))}")
    prices, cache_factor = provider_info("gemini")
    model = next(iter(ok.values()))["model"]
    print(f"토큰 입력 {usage['input']:,} · 캐시읽기 {usage['cache_read']:,} · 출력 {usage['output']:,} · "
          f"코드 단가 기준 비용 ≈${L.estimate_cost(usage, prices, model, cache_factor):,.2f} (파일에 남은 호출만, 재시도 중 버려진 응답은 빠짐)")

    s = pd.DataFrame([{"ODINO": o, "unscorable": r["parsed"]["unscorable"], "sev": r["parsed"]["potential_severity"]}
                      for o, r in ok.items()])
    s = s.merge(meta[["ODINO", "LDATE"]], on="ODINO")
    scorable = s[~s["unscorable"]]
    print("\n== 점수 분포 (집계)")
    print(f"점수 불가 {int(s['unscorable'].sum()):,} ({s['unscorable'].mean():.1%})")
    dist = scorable["sev"].value_counts().reindex(range(4), fill_value=0)
    print("심각도: " + " · ".join(f"{k}점 {v:,} ({v / len(scorable):.1%})" for k, v in dist.items()))
    print(f"2점 이상 {int((scorable['sev'] >= 2).sum()):,} ({(scorable['sev'] >= 2).mean():.1%} / 점수 가능 {len(scorable):,})")
    year = s.assign(year=s["LDATE"].str[:4], ge2=(s["sev"] >= 2) & ~s["unscorable"])
    t = year.groupby("year").agg(n=("ODINO", "size"), unscorable=("unscorable", "sum"), ge2=("ge2", "sum"))
    print("연도별 (건수 · 점수 불가 비율 · 점수 가능 중 2점 이상 비율)")
    for y, row in t.iterrows():
        usable = row["n"] - row["unscorable"]
        print(f"  {y}  {int(row['n']):>6,}  {row['unscorable'] / row['n']:6.1%}  {row['ge2'] / usable if usable else float('nan'):6.1%}")

    text = dict(zip(meta["ODINO"], meta[args.text_col]))
    print("\n== 근거 인용이 원문에 그대로 있는 비율 (대소문자 · 공백 · 따옴표만 맞춤)")
    for field, label in (("severity_quote", "심각도"), ("recurrence_quote", "재발")):
        n = hit = 0
        for o, r in ok.items():
            q = norm(r["parsed"]["evidence"][field] or "")
            if not q:
                continue
            n += 1
            hit += q in norm(text[o])
        print(f"{label}: {hit:,} / {n:,} ({hit / n:.1%})" if n else f"{label}: 인용 없음")


if __name__ == "__main__":
    main()
