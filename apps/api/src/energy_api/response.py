"""统一响应封装（docs/03 §5.1）。

所有接口返回 {request_id, data, error} 三段式，错误也不例外。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ErrorPayload(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}


class Envelope[T](BaseModel):
    request_id: str
    data: T | None = None
    error: ErrorPayload | None = None


def ok[T](request_id: str, data: T) -> Envelope[T]:
    return Envelope[T](request_id=request_id, data=data, error=None)


def fail(request_id: str, code: str, message: str, **details: Any) -> Envelope[None]:
    return Envelope[None](
        request_id=request_id,
        data=None,
        error=ErrorPayload(code=code, message=message, details=details),
    )
