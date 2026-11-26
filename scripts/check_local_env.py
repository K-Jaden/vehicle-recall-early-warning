"""로컬 LLM 점수화를 돌리기 전 환경 점검 (읽기만 한다. 점수화 결과 파일은 건드리지 않는다).

점검 항목: 파이썬 · 패키지 / 입력 파일(complaints_prepared.parquet)과 프롬프트 해시 / GPU(nvidia-smi) /
Ollama 서버 · 설치 모델 / 모델을 실제로 한 번 올려 GPU에 얼마나 올라갔는지(size_vram).

  python -X utf8 scripts/check_local_env.py                 # 기본 모델 qwen3:4b
  python -X utf8 scripts/check_local_env.py --model qwen3:8b
  python -X utf8 scripts/check_local_env.py --no-load       # 모델 적재 없이 목록만

GPU 사용 비율이 100%가 아니면(모델 일부가 CPU로 밀림) 속도가 크게 떨어진다. 그때는 더 작은 모델이나 더 짧은 num_ctx를 쓴다.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_PROMPT_SHA = "35a96b8430c7"
EXPECTED_ELIGIBLE = 63_510
HOST = "http://localhost:11434"


def line(ok: bool | None, msg: str) -> None:
    print(f"[{'OK' if ok else ('--' if ok is None else '!!')}] {msg}")


def http(path: str, body: dict | None = None, timeout: float = 600):
    req = urllib.request.Request(HOST + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3:4b")
    ap.add_argument("--no-load", action="store_true")
    args = ap.parse_args()
    bad = 0

    line(sys.version_info >= (3, 11), f"파이썬 {platform.python_version()} ({platform.system()}) — 3.11 이상 필요")
    for mod in ("pandas", "pyarrow", "yaml", "dotenv", "httpx"):
        try:
            importlib.import_module(mod)
            line(True, f"패키지 {mod}")
        except ImportError:
            line(False, f"패키지 {mod} 없음 → pip install -r requirements.txt (로컬 점수화만 할 거면 pandas pyarrow pyyaml python-dotenv httpx)")
            bad += 1

    p = ROOT / "data/interim/complaints_prepared.parquet"
    if p.exists():
        import pandas as pd
        df = pd.read_parquet(p, columns=["ODINO", "score_eligible"])
        n = int(df["score_eligible"].sum())
        line(n == EXPECTED_ELIGIBLE, f"complaints_prepared.parquet {len(df):,}행, 점수화 대상 {n:,}건 (기대값 {EXPECTED_ELIGIBLE:,})")
        bad += n != EXPECTED_ELIGIBLE
    else:
        line(False, f"{p} 없음 — 꾸러미(handoff/desktop_bundle.zip)의 data/interim/ 을 레포 같은 위치에 풀어야 한다")
        bad += 1
    pf = ROOT / "configs/prompts/complaint_scoring_v0.1.md"
    if pf.exists():
        sha = hashlib.sha256(pf.read_text(encoding="utf-8").encode("utf-8")).hexdigest()[:12]
        line(sha == EXPECTED_PROMPT_SHA, f"프롬프트 해시 {sha} (기대값 {EXPECTED_PROMPT_SHA}; 다르면 프롬프트가 바뀐 것이라 이 노트북 결과와 직접 비교할 수 없다)")
    else:
        line(False, "configs/prompts/complaint_scoring_v0.1.md 없음")
        bad += 1

    if shutil.which("nvidia-smi"):
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader"],
                             capture_output=True, text=True).stdout.strip()
        line(True, f"GPU: {out}")
    else:
        line(None, "nvidia-smi 없음 — NVIDIA 드라이버가 없거나 GPU가 없다. Ollama가 CPU로 돈다(느림)")

    try:
        tags = http("/api/tags", timeout=5)
        names = [m["name"] for m in tags.get("models", [])]
        line(True, f"Ollama 서버 응답, 설치 모델: {names}")
    except Exception as e:  # noqa: BLE001
        line(False, f"Ollama 서버에 연결할 수 없다({HOST}): {e}. Ollama를 설치·실행했는지 확인")
        sys.exit(1)
    if args.model not in names:
        line(False, f"모델 {args.model} 미설치 → ollama pull {args.model}")
        sys.exit(1)
    if args.no_load:
        sys.exit(1 if bad else 0)

    t = time.time()
    http("/api/chat", {"model": args.model, "stream": False, "think": False, "keep_alive": "10m",
                       "messages": [{"role": "user", "content": "Say OK."}], "options": {"num_predict": 8, "num_ctx": 4096}})
    dt = time.time() - t
    for m in http("/api/ps", timeout=10).get("models", []):
        if m["name"] == args.model:
            frac = m.get("size_vram", 0) / m["size"] if m.get("size") else 0
            line(frac > 0.99, f"{args.model} 적재 {m['size'] / 1e9:.1f}GB 중 GPU {frac:.0%} (첫 호출 {dt:.1f}초) "
                              + ("" if frac > 0.99 else "— 일부가 CPU에 있어 느리다. 작은 모델 · 짧은 num_ctx 검토"))
            bad += frac <= 0.99
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
