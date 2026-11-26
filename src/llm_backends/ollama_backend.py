"""로컬 Ollama 백엔드 (http://localhost:11434). 키 · 비용 없음, 속도는 하드웨어에 달려 있다.

- 응답 형식은 Ollama의 `format`(JSON 스키마)로 강제한다. 값 범위는 validate()가 한 번 더 확인한다.
- Qwen3 계열은 `think: false`로 생각 출력을 끈다 (Gemini 2.5 Flash-Lite의 thinking_budget=0에 해당).
- temperature=0 · seed 고정. 같은 모델 · 같은 프롬프트면 재현되지만, 모델 파일(양자화)이 다르면 결과도 다르다.
  모델 이름과 함께 Ollama가 돌려주는 모델 정보는 기록하지 않으므로, 실행 때 `ollama show <모델>`의 digest를 따로 적어 둔다.
- 프롬프트(v0.1)는 Gemini 기준으로 다듬은 것이라, 로컬 모델 결과는 Gemini 결과와 섞지 않고 사람 판정으로 다시 검증해야 한다.
- 로컬은 한 번에 한 건씩(--concurrency 1)이 기본 권장이다. 요청이 몰리면 서버 대기열에서 시간만 늘어난다.
"""
from __future__ import annotations

import os

import httpx

from .base import BadRequestLLMError, CallResult, FatalLLMError, user_message

PRICES: dict = {}  # 로컬이라 비용 없음
CACHE_READ_FACTOR = 1.0
BASE_URL = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
if not BASE_URL.startswith("http"):
    BASE_URL = "http://" + BASE_URL


class OllamaBackend:
    provider = "ollama"
    prices = PRICES

    def __init__(self, model: str, schema: dict, seed: int = 42, num_ctx: int = 4096, dry: bool = False):
        self.model, self.seed, self.num_ctx, self.schema = model, seed, num_ctx, schema
        self.client = None if dry else httpx.AsyncClient(timeout=httpx.Timeout(1200.0, connect=10.0))

    def body(self, system: str, text: str, max_tokens: int) -> dict:
        return {
            "model": self.model, "stream": False, "think": False, "keep_alive": "30m", "format": self.schema,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_message(text)}],
            "options": {"temperature": 0, "seed": self.seed, "num_ctx": self.num_ctx, "num_predict": max_tokens},
        }

    def describe_request(self, system: str, text: str, max_tokens: int) -> dict:
        b = self.body(system, text, max_tokens)
        b["messages"][0]["content"] = system[:200] + " ...[생략]"
        return b

    async def call(self, system: str, text: str, max_tokens: int = 700) -> CallResult:
        try:
            r = await self.client.post(f"{BASE_URL}/api/chat", json=self.body(system, text, max_tokens))
        except httpx.ConnectError as e:
            raise FatalLLMError(f"Ollama 서버에 연결할 수 없습니다({BASE_URL}). Ollama를 실행했는지 확인하세요.") from e
        if r.status_code == 404:
            raise FatalLLMError(f"모델 없음: {self.model} (`ollama pull {self.model}`) · {r.text[:200]}")
        if r.status_code == 400:
            raise BadRequestLLMError(r.text[:400])
        r.raise_for_status()
        d = r.json()
        done = d.get("done_reason")
        raw = (d.get("message") or {}).get("content") or None
        status = "max_tokens" if done == "length" else ("ok" if raw else "empty")
        usage = {"input": d.get("prompt_eval_count") or 0, "output": d.get("eval_count") or 0, "cache_read": 0, "cache_write": 0}
        return CallResult(raw=raw, usage=usage, status=status, stop_reason=done, model_version=self.model)

    async def close(self) -> None:
        if self.client is not None:
            await self.client.aclose()
