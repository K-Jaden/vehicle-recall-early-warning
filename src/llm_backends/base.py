"""LLM 제공자 공통 인터페이스. 제공자별 SDK 코드는 gemini_backend.py / claude_backend.py에만 둔다."""
from __future__ import annotations

from dataclasses import dataclass, field


class FatalLLMError(Exception):
    """인증 · 권한 · 모델 없음 · 일일 한도 소진 등 계속해도 소용없는 오류. 실행 전체를 멈춘다."""


class BadRequestLLMError(Exception):
    """요청 형식 오류(400). 같은 요청을 다시 보내도 소용없다."""


@dataclass
class CallResult:
    raw: str | None
    usage: dict = field(default_factory=dict)  # input, output, cache_read, cache_write (청구 기준 토큰)
    status: str = "ok"  # ok | max_tokens | blocked | empty
    stop_reason: str | None = None
    model_version: str | None = None


def user_message(text: str) -> str:
    return f"<complaint>\n{text}\n</complaint>"
