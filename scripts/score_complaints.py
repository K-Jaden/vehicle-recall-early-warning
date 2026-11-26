"""신고 글 LLM 점수화 실행기 (코드북 v0.1-provisional). 기본 제공자: Google Gemini.

예)
  # 비용 어림 (API 호출 없음)
  python -X utf8 scripts/score_complaints.py --estimate
  # 요청 형태만 확인 (호출 없음 · 키 불필요)
  python -X utf8 scripts/score_complaints.py --dry-run --limit 3 --out data/interim/llm/x.jsonl
  # 파일럿 (표본 ID 파일의 글만)
  python -X utf8 scripts/score_complaints.py --model gemini-2.5-flash-lite --ids data/interim/pilot_sample.csv --out data/interim/llm/pilot_g25fl_r1.jsonl
  # 전체 실행 (중단 후 같은 명령으로 이어하기)
  python -X utf8 scripts/score_complaints.py --model gemini-2.5-flash-lite --out data/interim/llm/full_g25fl_v0.1.jsonl

API 키: 환경변수 GEMINI_API_KEY 또는 레포 루트 .env (git 제외). 키는 코드 · 로그에 남기지 않는다.
다른 제공자: --provider anthropic (ANTHROPIC_API_KEY 필요, 현재 보류).
로컬: --provider ollama --model qwen3:4b --concurrency 1 (키 불필요, Ollama 실행 필요. 프롬프트는 Gemini 기준이라 사람 판정으로 재검증).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import llm_scoring as L  # noqa: E402
from src.llm_backends import DEFAULT_MODEL, get_backend, provider_info  # noqa: E402
from src.llm_backends.base import FatalLLMError  # noqa: E402


def load_items(args) -> list[tuple[str, str]]:
    df = pd.read_parquet(args.input)
    df = df[df["score_eligible"]]
    if args.ids:
        ids = pd.read_csv(args.ids, dtype=str, encoding="utf-8-sig")["ODINO"]
        skipped = set(ids) - set(df["ODINO"])
        if skipped:  # 조용히 줄어들면 표본 크기가 바뀐 걸 모르고 지나간다
            print(f"[경고] --ids {len(set(ids)):,}건 중 {len(skipped):,}건은 점수화 대상(score_eligible)이 아니라 건너뛴다. "
                  f"사유는 complaints_prepared.parquet 의 exclusion_codes 참고", file=sys.stderr)
        df = df[df["ODINO"].isin(set(ids))]
    if args.limit:
        df = df.head(args.limit)
    return list(zip(df["ODINO"].astype(str), df[args.text_col]))


def estimate(args) -> None:
    df = pd.read_parquet(args.input)
    df = df[df["score_eligible"]]
    system, sha = L.load_prompt(args.prompt)
    prices, cache_factor = provider_info(args.provider)
    p_tok = len(system) / 3.8  # 영어 프롬프트 토큰 어림
    t_tok = df[args.text_col].str.len().sum() / 3.8
    n = len(df)
    out_tok = 190  # JSON + 근거 문장 어림 (생각 토큰이 켜지는 모델은 더 늘 수 있다)
    print(f"[{args.provider}] 대상 {n:,}건 · 프롬프트 ≈{p_tok:,.0f} 토큰 · 글 합계 ≈{t_tok/1e6:.1f}M 토큰 · 출력 ≈{out_tok}/건 (프롬프트 해시 {sha})")
    print(f"{'모델':24s} {'캐시 없음':>12s} {'캐시 적용':>12s} {'Batch(캐시 없음)':>16s}")
    for m, (pin, pout) in prices.items():
        nocache = (n * p_tok + t_tok) * pin / 1e6 + n * out_tok * pout / 1e6
        cache = (n * p_tok * cache_factor + t_tok) * pin / 1e6 + n * out_tok * pout / 1e6
        print(f"{m:24s} ${nocache:11,.2f} ${cache:11,.2f} ${nocache/2:15,.2f}")
    print("※ 표준 요금 어림값 (100만 토큰당 단가 × 토큰 어림). 실제 비용은 실행 후 usage로 확정한다.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="gemini", choices=["gemini", "anthropic", "ollama"])
    ap.add_argument("--input", type=Path, default=ROOT / "data/interim/complaints_prepared.parquet")
    ap.add_argument("--ids", type=Path, help="ODINO 열이 있는 CSV (표본)")
    ap.add_argument("--text-col", default="text_masked", choices=["text_masked", "text_clean"])
    ap.add_argument("--prompt", type=Path, default=ROOT / "configs/prompts/complaint_scoring_v0.1.md")
    ap.add_argument("--model", default=None, help="기본: 제공자별 기본 모델")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--max-tokens", type=int, default=700)
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="첫 요청만 출력하고 호출하지 않는다 (키 불필요)")
    args = ap.parse_args()
    args.model = args.model or DEFAULT_MODEL[args.provider]

    if args.estimate:
        return estimate(args)
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    system, sha = L.load_prompt(args.prompt)
    items = load_items(args)
    if args.out is None:
        sys.exit("--out 필요")
    done = L.done_ids(args.out)
    todo = [(o, t) for o, t in items if o not in done]
    print(f"{args.provider}/{args.model} · 프롬프트 {sha} · 대상 {len(items):,} · 이미 완료 {len(done):,} · 남음 {len(todo):,}")
    try:
        backend = get_backend(args.provider, args.model, L.SCHEMA, dry=args.dry_run)
    except FatalLLMError as e:
        sys.exit(str(e))
    if args.dry_run:
        print(json.dumps(backend.describe_request(system, todo[0][1] if todo else "example", args.max_tokens), ensure_ascii=False, indent=2))
        return
    if not todo:
        print("남은 항목이 없습니다.")
        return
    stats = asyncio.run(L.run_scoring(todo, backend=backend, system=system, prompt_sha=sha, out_path=args.out,
                                      concurrency=args.concurrency, max_tokens=args.max_tokens))
    prices, cache_factor = provider_info(args.provider)
    print(f"완료 {stats['n']:,}건 · 성공 {stats['ok']:,} · 실패 {stats['n']-stats['ok']:,}")
    print(f"토큰 입력 {stats.get('input',0):,} · 캐시읽기 {stats.get('cache_read',0):,} · 출력(생각 포함) {stats.get('output',0):,} · "
          f"비용 ≈${L.estimate_cost(stats, prices, args.model, cache_factor):,.2f}")
    if stats.get("fatal"):
        print(f"!! 중단: {stats['fatal']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
