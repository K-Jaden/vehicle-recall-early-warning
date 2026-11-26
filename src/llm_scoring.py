"""LLM 신고 글 점수화 (docs/llm-codebook.md v0.1-provisional).

제공자(Gemini 기본 · Claude 보류)에 관계없이 공통인 부분만 둔다: 스키마 · 검증 · 이어하기 · 실행 루프 · 비용 계산.
제공자별 SDK 호출은 src/llm_backends/ 에 있다.

원칙
- 마스킹된 글(text_masked)만 모델에 보낸다 (src/text_prep.py).
- 응답은 JSON 스키마로 강제하고, 원본 응답 · 토큰 사용량 · 실제 응답 모델 버전을 한 줄(JSONL)씩 즉시 저장한다
  (중단 후 이어하기 가능). 재현성은 모델 ID 고정 + 프롬프트 해시 + 원본 응답 저장 + 반복 실행 일치도로 확보한다.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path

from .llm_backends.base import BadRequestLLMError, FatalLLMError

FAILURE_MODES = ["fire_smoke", "propulsion_loss", "engine_damage", "transmission_drivetrain", "braking", "steering",
                 "electrical_12v", "hv_battery_charging", "airbag_restraint", "unintended_accel_shift", "other"]

SCHEMA = {
    "type": "object",
    "properties": {
        "unscorable": {"type": "boolean"},
        "potential_severity": {"type": "integer", "enum": [0, 1, 2, 3]},
        "failure_modes": {"type": "array", "items": {"type": "string", "enum": FAILURE_MODES}},
        "recurrence": {"type": "integer", "enum": [0, 1]},
        "specificity": {"type": "integer", "enum": [0, 1, 2]},
        "driving_context": {"type": "string", "enum": ["in_motion", "stationary", "unknown"]},
        "evidence": {
            "type": "object",
            "properties": {"severity_quote": {"type": "string"}, "recurrence_quote": {"type": "string"}},
            "required": ["severity_quote", "recurrence_quote"],
            "additionalProperties": False,
        },
    },
    "required": ["unscorable", "potential_severity", "failure_modes", "recurrence", "specificity", "driving_context", "evidence"],
    "additionalProperties": False,
}


def load_prompt(path: str | Path) -> tuple[str, str]:
    text = Path(path).read_text(encoding="utf-8")
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def validate(obj: dict) -> str | None:
    """스키마 밖 값이 있으면 사유 문자열, 정상이면 None. (구조화 출력이 보장하지만 이중 확인)"""
    try:
        if not isinstance(obj.get("unscorable"), bool):
            return "unscorable"
        if obj["potential_severity"] not in (0, 1, 2, 3) or obj["recurrence"] not in (0, 1) or obj["specificity"] not in (0, 1, 2):
            return "score_range"
        if not isinstance(obj["failure_modes"], list) or any(m not in FAILURE_MODES for m in obj["failure_modes"]):
            return "failure_mode"
        if obj["driving_context"] not in ("in_motion", "stationary", "unknown"):
            return "driving_context"
    except (KeyError, TypeError, AttributeError):
        return "missing_field"
    return None


def done_ids(path: Path) -> set[str]:
    """이미 성공 저장된 신고 번호 (이어하기용). 실패 기록은 다음 실행에서 다시 시도한다."""
    ids: set[str] = set()
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("parsed") is not None:
                    ids.add(str(r["ODINO"]))
    return ids


async def _score_one(backend, sem, odino, text, system, prompt_sha, out_f, lock, stats, max_tokens, retries, abort):
    rec = {"ODINO": str(odino), "provider": backend.provider, "model": backend.model, "prompt_sha": prompt_sha,
           "parsed": None, "error": None}
    async with sem:
        if abort.is_set():
            return None
        for attempt in range(retries + 1):
            try:
                res = await backend.call(system, text, max_tokens)
                rec["usage"], rec["stop_reason"], rec["raw"], rec["model_version"] = res.usage, res.stop_reason, res.raw, res.model_version
                if res.status != "ok":
                    rec["error"] = res.status
                    if res.status == "blocked":
                        break  # 차단은 다시 보내도 같다
                    continue
                obj = json.loads(res.raw)
                bad = validate(obj)
                if bad:
                    rec["error"] = f"invalid:{bad}"
                    continue
                rec["parsed"], rec["error"] = obj, None
                break
            except json.JSONDecodeError:
                rec["error"] = "json_decode"
            except FatalLLMError as e:
                abort.set()
                stats["fatal"] = str(e)
                return None
            except BadRequestLLMError as e:
                rec["error"] = f"bad_request:{str(e)[:300]}"
                stats["bad_request"] = stats.get("bad_request", 0) + 1
                break
            except Exception as e:  # 재시도 소진 · 네트워크 등
                rec["error"] = f"{type(e).__name__}:{str(e)[:150]}"
                break
    rec["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    async with lock:
        out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        out_f.flush()
        stats["n"] += 1
        stats["ok"] += rec["parsed"] is not None
        for k, v in (rec.get("usage") or {}).items():
            stats[k] = stats.get(k, 0) + (v or 0)
        # 처음부터 요청 형식이 계속 거부되면 비용만 쓰므로 일찍 멈춘다 (설정 오류 의심)
        if stats.get("bad_request", 0) >= 10 and stats["ok"] == 0:
            stats["fatal"] = f"요청이 계속 거부됨(400): {rec['error']}"
            abort.set()
        if stats["n"] % 200 == 0:
            el = time.time() - stats["t0"]
            print(f"  {stats['n']:,} done  ok={stats['ok']:,}  {stats['n']/el:.1f}/s  err={stats['n']-stats['ok']:,}", flush=True)
    return rec


async def run_scoring(items: list[tuple[str, str]], *, backend, system: str, prompt_sha: str, out_path: Path,
                      concurrency: int = 16, max_tokens: int = 700, retries: int = 1) -> dict:
    """items = [(ODINO, masked_text), ...]. 결과는 out_path(JSONL)에 이어붙인다."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sem, lock, abort = asyncio.Semaphore(concurrency), asyncio.Lock(), asyncio.Event()
    stats = {"n": 0, "ok": 0, "t0": time.time()}
    try:
        with out_path.open("a", encoding="utf-8") as f:
            await asyncio.gather(*[_score_one(backend, sem, o, t, system, prompt_sha, f, lock, stats, max_tokens, retries, abort)
                                   for o, t in items])
    finally:
        await backend.close()
    return stats


def estimate_cost(stats: dict, prices: dict, model: str, cache_factor: float) -> float:
    pin, pout = prices.get(model, (0, 0))
    return (stats.get("input", 0) * pin + stats.get("cache_read", 0) * pin * cache_factor
            + stats.get("cache_write", 0) * pin * 1.25 + stats.get("output", 0) * pout) / 1e6
