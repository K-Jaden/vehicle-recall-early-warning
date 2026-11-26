"""규칙 단위 테스트(기준 사례) 실행기. 코드북 규칙을 모델이 따르는지 보는 시험이지, 점수화 정확도의 증거가 아니다.

  # 라운드 0: 현재 프롬프트(v0.1)로 기준선
  python -X utf8 scripts/run_gold_tests.py --provider ollama --model qwen3.5:9b --prompt configs/prompts/complaint_scoring_v0.1.md --note "R0 baseline v0.1"
  # 라운드 1: 수정한 프롬프트로, 직전 라운드와 비교
  python -X utf8 scripts/run_gold_tests.py --provider ollama --model qwen3.5:9b --prompt configs/prompts/complaint_scoring_v0.2.md --prev data/interim/llm/gold_<직전>.jsonl --note "R1 v0.2"
  # 이미 돌린 결과만 다시 채점 (모델 호출 없음)
  python -X utf8 scripts/run_gold_tests.py --eval-only data/interim/llm/gold_<파일>.jsonl --prompt configs/prompts/complaint_scoring_v0.2.md

- 홀드아웃(split: holdout) 사례는 틀린 것의 글 · 기대값을 기본으로 숨기고 통과율만 보여 준다(규칙 문구를 사례에 끼워 맞추는 과적합을 막으려는 장치). 보려면 --show-holdout.
- 매 실행은 새 결과 파일(data/interim/llm/gold_<모델>_<프롬프트해시>_<시각>.jsonl)에 쓰고, 요약 한 줄을 data/interim/llm/gold_rounds.csv 에 덧붙인다.
- 증거 인용(severity_quote)이 글의 부분 문자열인지도 함께 검사한다(코드북 7절의 미구현 자동 검사).
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import llm_scoring as L  # noqa: E402
from src.llm_backends import DEFAULT_MODEL, get_backend  # noqa: E402
from src.llm_backends.base import FatalLLMError  # noqa: E402

LLM_DIR = ROOT / "data/interim/llm"
ROUNDS_CSV = LLM_DIR / "gold_rounds.csv"


def load_gold(path: Path) -> tuple[list[dict], str]:
    raw = path.read_text(encoding="utf-8")
    cases = yaml.safe_load(raw)["cases"]
    ids = [c["id"] for c in cases]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        sys.exit(f"기준 사례 id 중복: {sorted(dup)}")
    return cases, hashlib.sha256(raw.replace("\r\n", "\n").encode("utf-8")).hexdigest()[:12]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def load_results(path: Path) -> dict[str, dict]:
    """같은 id가 여러 번 있으면 성공한 마지막 기록을 쓴다."""
    out: dict[str, dict] = {}
    for ln in path.open(encoding="utf-8"):
        try:
            r = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if r.get("parsed") is not None or str(r["ODINO"]) not in out:
            out[str(r["ODINO"])] = r
    return out


def check(case: dict, rec: dict | None) -> list[str]:
    """기대와 다른 점의 목록. 비어 있으면 통과."""
    if rec is None or rec.get("parsed") is None:
        return [f"출력 실패({(rec or {}).get('error', '결과 없음')})"]
    p, exp, fails = rec["parsed"], case["expect"], []
    for key in ("unscorable", "potential_severity", "driving_context", "recurrence"):
        if key in exp and p.get(key) != exp[key]:
            fails.append(f"{key}: 기대 {exp[key]} / 실제 {p.get(key)}")
    modes = set(p.get("failure_modes") or [])
    missing = set(exp.get("modes_include", [])) - modes
    if missing:
        fails.append(f"failure_modes에 없음: {sorted(missing)} (실제 {sorted(modes)})")
    extra = set(exp.get("modes_exclude", [])) & modes
    if extra:
        fails.append(f"failure_modes에 있으면 안 됨: {sorted(extra)}")
    return fails


def quote_status(case: dict, rec: dict | None) -> bool | None:
    """True/False = 인용이 글의 부분 문자열인가. None = 검사 대상 아님(점수화 불가 또는 출력 실패)."""
    if rec is None or rec.get("parsed") is None or rec["parsed"].get("unscorable"):
        return None
    q = (rec["parsed"].get("evidence") or {}).get("severity_quote", "")
    return bool(q.strip()) and norm(q) in norm(case["text"])


async def run_model(cases, args, system: str, sha: str, out: Path) -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    try:
        backend = get_backend(args.provider, args.model, L.SCHEMA)
    except FatalLLMError as e:
        sys.exit(str(e))
    items = [(c["id"], c["text"]) for c in cases]
    print(f"{args.provider}/{args.model} · 프롬프트 {sha} · 기준 사례 {len(items)}건 → {out.name}")
    stats = await L.run_scoring(items, backend=backend, system=system, prompt_sha=sha, out_path=out,
                                concurrency=args.concurrency, max_tokens=args.max_tokens)
    if stats.get("fatal"):
        sys.exit(f"!! 중단: {stats['fatal']}")
    el = time.time() - stats["t0"]
    print(f"완료 {stats['n']}건 · 성공 {stats['ok']} · {el / max(stats['n'], 1):.1f}초/건 · 출력 토큰 평균 {stats.get('output', 0) / max(stats['n'], 1):.0f}")


def pct(a: int, b: int) -> str:
    return f"{a}/{b}" + (f" ({a / b:.0%})" if b else "")


def report(cases, res, gold_sha, prompt_sha, model, prev_res, show_holdout) -> dict:
    verdict = {c["id"]: check(c, res.get(c["id"])) for c in cases}
    ok = {i: not f for i, f in verdict.items()}
    clear = [c for c in cases if not c.get("gray")]
    gray = [c for c in cases if c.get("gray")]
    tune = [c for c in clear if c["split"] == "tune"]
    hold = [c for c in clear if c["split"] == "holdout"]
    n_pass = lambda cs: sum(ok[c["id"]] for c in cs)  # noqa: E731
    parse_fail = sum(1 for c in cases if (res.get(c["id"]) or {}).get("parsed") is None)
    qs = [quote_status(c, res.get(c["id"])) for c in cases]
    q_checked = [q for q in qs if q is not None]

    print(f"\n=== 기준 사례 결과 · 모델 {model} · 프롬프트 {prompt_sha} · gold {gold_sha} ===")
    print(f"명확한 사례 통과  {pct(n_pass(clear), len(clear))}   (tune {pct(n_pass(tune), len(tune))} · holdout {pct(n_pass(hold), len(hold))})")
    print(f"회색 사례 통과    {pct(n_pass(gray), len(gray))}   (사람도 갈릴 수 있는 사례라 합격률에서 따로 센다)")
    print(f"출력 형식 실패    {parse_fail}건")
    print(f"증거 인용이 글의 부분 문자열    {pct(sum(q_checked), len(q_checked))}")

    print("\n[규칙별 통과 (명확한 사례만)]")
    by_rule: dict[str, list[dict]] = defaultdict(list)
    for c in clear:
        by_rule[c["rule"]].append(c)
    for rule, cs in by_rule.items():
        print(f"  {rule:12s} {pct(n_pass(cs), len(cs))}")

    pairs: dict[str, list[dict]] = defaultdict(list)
    for c in cases:
        if c.get("pair"):
            pairs[c["pair"]].append(c)
    print("\n[짝 시험: 결정적 사실 하나만 다른 두 글을 둘 다 맞혔는가]")
    for name, cs in pairs.items():
        both = all(ok[c["id"]] for c in cs)
        sev = [(res.get(c["id"]) or {}).get("parsed", {}) for c in cs]
        sev = [p.get("potential_severity") if p else None for p in sev]
        exp_sev = [c["expect"].get("potential_severity") for c in cs]
        collapsed = len(set(exp_sev)) > 1 and len(set(sev)) == 1 and None not in sev
        tag = "둘 다 맞음" if both else ("두 글을 구분하지 못함(같은 점수)" if collapsed else "한쪽 틀림")
        print(f"  {name:16s} 기대 {exp_sev} 실제 {sev}  → {tag}" + ("  [회색 포함]" if any(c.get('gray') for c in cs) else ""))

    print("\n[틀린 사례]")
    shown = 0
    hidden = []
    for c in cases:
        if ok[c["id"]]:
            continue
        if c["split"] == "holdout" and not show_holdout:
            hidden.append(c["id"])
            continue
        shown += 1
        print(f"  {c['id']} ({c['rule']}{', 회색' if c.get('gray') else ''}) " + " / ".join(verdict[c["id"]]))
        print(f"      글: {c['text'][:150]}{'…' if len(c['text']) > 150 else ''}")
    if not shown:
        print("  (보여줄 틀린 tune 사례 없음)")
    if hidden:
        print(f"  holdout에서 틀린 {len(hidden)}건은 id만 표시: {hidden}  (내용 보기: --show-holdout)")

    if prev_res is not None:
        prev_ok = {c["id"]: not check(c, prev_res.get(c["id"])) for c in cases}
        fixed = [i for i in ok if ok[i] and not prev_ok[i]]
        broke = [i for i in ok if not ok[i] and prev_ok[i]]
        print(f"\n[직전 라운드와 비교] 새로 맞음 {len(fixed)}건 {fixed} · 새로 틀림(회귀) {len(broke)}건 {broke}")
        if broke:
            print("  회귀가 있으면 이번 변경을 그대로 채택하지 말고 원인을 먼저 본다.")
    return {"n": len(cases), "pass_clear": n_pass(clear), "n_clear": len(clear), "pass_tune": n_pass(tune), "n_tune": len(tune),
            "pass_holdout": n_pass(hold), "n_holdout": len(hold), "pass_gray": n_pass(gray), "n_gray": len(gray),
            "parse_fail": parse_fail, "quote_ok": sum(q_checked), "quote_n": len(q_checked)}


def append_log(row: dict) -> None:
    ROUNDS_CSV.parent.mkdir(parents=True, exist_ok=True)
    new = not ROUNDS_CSV.exists()
    with ROUNDS_CSV.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="ollama", choices=["gemini", "anthropic", "ollama"])
    ap.add_argument("--model", default=None)
    ap.add_argument("--prompt", type=Path, default=ROOT / "configs/prompts/complaint_scoring_v0.2.md")
    ap.add_argument("--gold", type=Path, default=ROOT / "configs/gold/rule_cases.yaml")
    ap.add_argument("--out", type=Path, help="결과 파일(기본: 모델 · 프롬프트 해시 · 시각으로 자동)")
    ap.add_argument("--prev", type=Path, help="직전 라운드 결과 파일(회귀 비교)")
    ap.add_argument("--eval-only", type=Path, help="모델 호출 없이 이 결과 파일만 채점")
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--max-tokens", type=int, default=700)
    ap.add_argument("--note", default="", help="gold_rounds.csv 에 남길 메모")
    ap.add_argument("--show-holdout", action="store_true")
    ap.add_argument("--no-log", action="store_true")
    args = ap.parse_args()
    args.model = args.model or DEFAULT_MODEL[args.provider]

    cases, gold_sha = load_gold(args.gold)
    system, sha = L.load_prompt(args.prompt)
    if args.eval_only:
        out = args.eval_only
    else:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        out = args.out or LLM_DIR / f"gold_{args.model.replace(':', '-')}_{sha}_{stamp}.jsonl"
        asyncio.run(run_model(cases, args, system, sha, out))
    res = load_results(out)
    models = {(r.get("model"), r.get("prompt_sha")) for r in res.values()}
    if len(models) > 1:
        print(f"[경고] 결과 파일에 모델 · 프롬프트가 섞여 있다: {models}")
    prev_res = load_results(args.prev) if args.prev else None
    model = next(iter(models))[0] if models else args.model
    summary = report(cases, res, gold_sha, sha, model, prev_res, args.show_holdout)
    if not args.no_log:
        append_log({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": model, "prompt_sha": sha, "gold_sha": gold_sha,
                    **summary, "out": out.name, "note": args.note})
        print(f"\n요약 한 줄을 {ROUNDS_CSV.relative_to(ROOT)} 에 덧붙였다.")


if __name__ == "__main__":
    main()
