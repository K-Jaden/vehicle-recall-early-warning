"""Anthropic Claude API 백엔드 (보류 — 현재 기본 제공자는 Gemini). 나중에 비교 실험이 필요할 때 쓴다.

- temperature · top_p · top_k는 보내지 않는다 (API가 400 반환).
- 모델별 생각(thinking) 설정: haiku-5-5는 끄기, sonnet-5-5는 between_tools, opus-5-5는 끌 수 없어 effort만 낮춘다.
"""
from __future__ import annotations

import os

import anthropic

from .base import BadRequestLLMError, CallResult, FatalLLMError, user_message

PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}
BATCH_DISCOUNT = 0.5
CACHE_READ_FACTOR = 0.1

MODEL_PARAMS = {
    "claude-haiku-5-5": {"thinking": {"type": "disabled"}, "effort": "low"},
    "claude-sonnet-5-5": {"thinking": {"type": "between_tools"}, "effort": "low"},
    "claude-opus-5-5": {"thinking": None, "effort": "low"},
}


class ClaudeBackend:
    provider = "anthropic"
    prices = PRICES

    def __init__(self, model: str, schema: dict, dry: bool = False, **_):
        has_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
        if not has_key and not dry:
            raise FatalLLMError("ANTHROPIC_API_KEY가 없습니다.")
        self.model, self.schema = model, schema
        self.client = None if dry else anthropic.AsyncAnthropic(max_retries=6, timeout=120.0)

    def build_request(self, system: str, text: str, max_tokens: int) -> dict:
        p = MODEL_PARAMS.get(self.model, {"thinking": None, "effort": "low"})
        req = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user_message(text)}],
            "output_config": {"effort": p["effort"], "format": {"type": "json_schema", "schema": self.schema}},
        }
        if p["thinking"] is not None:
            req["thinking"] = p["thinking"]
        return req

    def describe_request(self, system: str, text: str, max_tokens: int) -> dict:
        req = self.build_request(system, text, max_tokens)
        req["system"][0]["text"] = system[:200] + " ...[생략]"
        req["output_config"]["format"]["schema"] = "<SCHEMA>"
        return req

    async def call(self, system: str, text: str, max_tokens: int = 700) -> CallResult:
        try:
            resp = await self.client.messages.create(**self.build_request(system, text, max_tokens))
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError) as e:
            raise FatalLLMError(str(e)[:300]) from e
        except anthropic.BadRequestError as e:
            raise BadRequestLLMError(str(e)[:400]) from e
        u = resp.usage
        usage = {"input": u.input_tokens, "output": u.output_tokens,
                 "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
                 "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
        raw = next((b.text for b in resp.content if b.type == "text"), "")
        status = "ok" if resp.stop_reason not in ("refusal", "max_tokens") else ("blocked" if resp.stop_reason == "refusal" else "max_tokens")
        return CallResult(raw=raw, usage=usage, status=status, stop_reason=resp.stop_reason, model_version=resp.model)

    async def close(self) -> None:
        if self.client is not None:
            await self.client.close()
