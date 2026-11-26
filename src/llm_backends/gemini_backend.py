"""Google Gemini API 백엔드 (google-genai SDK).

- 응답 형식은 JSON 스키마(`response_json_schema`)로 강제한다. Gemini 문서가 보증하는 키워드(type · enum · minimum/maximum ·
  properties · required · additionalProperties · items)만 쓰기 위해, 정수 enum은 minimum/maximum으로 바꿔 보낸다
  (값 범위는 validate()가 한 번 더 확인한다).
- 모델별 생각(thinking) 설정이 달라 표(THINKING)로 관리한다. 2.5 계열은 thinking_budget=0으로 끄고,
  3.x 계열은 thinking_level로 최소화한다. 설정이 거부되면 첫 요청들이 400이라 실행기가 바로 멈춘다.
- temperature=0 · seed 고정은 2.5 계열에만 쓴다 (3.x는 기본값 권장). 재현성은 모델 ID + 프롬프트 해시 +
  원본 응답 저장 + 반복 실행 일치도로 확보하고, 응답의 model_version도 기록한다.
- 429(분당 한도)는 지수 백오프로 재시도하고, 일일 한도 소진은 즉시 중단한다.
"""
from __future__ import annotations

import asyncio
import copy
import os
import random
import re

import httpx
from google import genai
from google.genai import errors, types

from .base import BadRequestLLMError, CallResult, FatalLLMError, user_message

# 100만 토큰당 USD (표준 요금, 2026-11 공식 가격표 기준). 생각 토큰은 출력 단가로 청구된다.
PRICES = {
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.6-flash": (0.75, 3.75),
    "gemini-3.8-flash": (0.75, 3.75),
}
BATCH_DISCOUNT = 0.5
CACHE_READ_FACTOR = 0.25  # 암묵적 캐시 읽기 토큰의 단가 비율 (보수적 어림)

THINKING = {
    "gemini-2.5-flash-lite": {"thinking_budget": 0},
    "gemini-2.5-flash": {"thinking_budget": 0},
}
DEFAULT_THINKING_3X = {"thinking_level": "MINIMAL"}
DETERMINISTIC = {"gemini-2.5-flash-lite", "gemini-2.5-flash"}

# 차량 화재 · 사고 신고 글이 안전 필터에 걸려 점수가 비는 것을 막기 위해 필터를 끈다 (입력은 공개 신고 글).
_SAFETY = [types.SafetySetting(category=c, threshold="BLOCK_NONE") for c in (
    "HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH", "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT")]


def api_key() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


def gemini_schema(schema: dict) -> dict:
    """정수 enum → minimum/maximum (Gemini 구조화 출력이 문서로 보증하는 키워드만 사용)."""
    s = copy.deepcopy(schema)

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "integer" and "enum" in node:
                vals = node.pop("enum")
                node["minimum"], node["maximum"] = min(vals), max(vals)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(s)
    return s


class GeminiBackend:
    provider = "gemini"
    prices = PRICES

    def __init__(self, model: str, schema: dict, seed: int = 42, max_attempts: int = 7, dry: bool = False):
        key = api_key()
        if not key and not dry:
            raise FatalLLMError("GEMINI_API_KEY가 없습니다. 레포 루트 .env에 넣거나 환경변수로 설정하세요 (키는 채팅에 붙여넣지 마세요).")
        self.model, self.seed, self.max_attempts = model, seed, max_attempts
        self.schema = gemini_schema(schema)
        self.client = None if dry else genai.Client(api_key=key, http_options=types.HttpOptions(timeout=120_000))

    def config(self, system: str, max_tokens: int) -> types.GenerateContentConfig:
        th = THINKING.get(self.model, DEFAULT_THINKING_3X if self.model.startswith("gemini-3") else None)
        kw = {}
        if th:
            kw["thinking_config"] = types.ThinkingConfig(**th)
        if self.model in DETERMINISTIC:
            kw["temperature"] = 0.0
        return types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=self.schema,
            max_output_tokens=max_tokens,
            seed=self.seed,
            safety_settings=_SAFETY,
            **kw,
        )

    def describe_request(self, system: str, text: str, max_tokens: int) -> dict:
        cfg = self.config(system, max_tokens).model_dump(exclude_none=True, mode="json")
        cfg["system_instruction"] = system[:200] + " ...[생략]"
        cfg["response_json_schema"] = self.schema
        return {"model": self.model, "contents": user_message(text), "config": cfg}

    async def call(self, system: str, text: str, max_tokens: int = 700) -> CallResult:
        cfg = self.config(system, max_tokens)
        resp = None
        for attempt in range(self.max_attempts):
            try:
                resp = await self.client.aio.models.generate_content(model=self.model, contents=user_message(text), config=cfg)
                break
            except errors.ClientError as e:
                msg = str(e)
                code = getattr(e, "code", None)
                if code in (401, 403, 404) or (code == 400 and ("API key" in msg or "API_KEY_INVALID" in msg)):
                    raise FatalLLMError(f"{code}: {msg[:300]}") from e  # 잘못된 키는 Gemini가 400으로 돌려준다
                if code == 429:
                    if "PerDay" in msg or "per day" in msg.lower():
                        # 앞 300자는 일반 문구뿐이라, 어떤 한도(무료 등급 · 한도 값 · 재시도 시각)인지 보이는 줄을 따로 뽑는다
                        quota = re.search(r"Quota exceeded for metric:[^\n]*", msg)
                        retry = re.search(r"Please retry in [^\n'\"]*", msg)
                        detail = " ".join(x.group(0) for x in (quota, retry) if x) or msg[:300]
                        raise FatalLLMError(f"일일 한도 소진: {detail[:500]}") from e
                    await asyncio.sleep(min(60, 2 ** attempt + random.random()))
                    continue
                if code == 400:
                    raise BadRequestLLMError(msg[:400]) from e
                raise
            except (errors.ServerError, httpx.HTTPError, asyncio.TimeoutError, ConnectionError):
                await asyncio.sleep(min(60, 2 ** attempt + random.random()))
        if resp is None:
            raise ConnectionError("재시도 소진(429/5xx/네트워크)")
        um = resp.usage_metadata
        cached = (getattr(um, "cached_content_token_count", 0) or 0) if um else 0
        usage = {
            "input": ((um.prompt_token_count or 0) - cached) if um else 0,
            "output": ((um.candidates_token_count or 0) + (getattr(um, "thoughts_token_count", 0) or 0)) if um else 0,
            "cache_read": cached,
            "cache_write": 0,
        }
        fr = resp.candidates[0].finish_reason if resp.candidates else None
        fr_name = getattr(fr, "name", str(fr)) if fr is not None else None
        block = getattr(getattr(resp, "prompt_feedback", None), "block_reason", None)
        try:
            raw = resp.text
        except Exception:  # 차단 · 빈 응답이면 .text가 예외를 낼 수 있다
            raw = None
        if block:
            status = "blocked"
        elif fr_name == "MAX_TOKENS":
            status = "max_tokens"
        elif not raw:
            status = "blocked" if fr_name not in (None, "STOP") else "empty"
        else:
            status = "ok"
        return CallResult(raw=raw, usage=usage, status=status,
                          stop_reason=fr_name or (getattr(block, "name", str(block)) if block else None),
                          model_version=getattr(resp, "model_version", None))

    async def close(self) -> None:
        if self.client is None:
            return
        try:
            await self.client.aio.aclose()
        except Exception:
            pass
