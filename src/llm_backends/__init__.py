"""제공자별 LLM 백엔드. 기본은 Gemini, Claude는 보류."""
from __future__ import annotations

DEFAULT_MODEL = {"gemini": "gemini-2.5-flash-lite", "anthropic": "claude-haiku-5-5", "ollama": "qwen3:4b"}


def get_backend(provider: str, model: str, schema: dict, dry: bool = False):
    if provider == "gemini":
        from .gemini_backend import GeminiBackend
        return GeminiBackend(model, schema, dry=dry)
    if provider == "anthropic":
        from .claude_backend import ClaudeBackend
        return ClaudeBackend(model, schema, dry=dry)
    if provider == "ollama":
        from .ollama_backend import OllamaBackend
        return OllamaBackend(model, schema, dry=dry)
    raise ValueError(f"알 수 없는 제공자: {provider}")


def provider_info(provider: str) -> tuple[dict, float]:
    """(모델별 100만 토큰당 가격표, 캐시 읽기 단가 비율)"""
    if provider == "gemini":
        from .gemini_backend import CACHE_READ_FACTOR, PRICES
    elif provider == "anthropic":
        from .claude_backend import CACHE_READ_FACTOR, PRICES
    elif provider == "ollama":
        from .ollama_backend import CACHE_READ_FACTOR, PRICES
    else:
        raise ValueError(f"알 수 없는 제공자: {provider}")
    return PRICES, CACHE_READ_FACTOR
