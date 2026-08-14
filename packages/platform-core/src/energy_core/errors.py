"""平台错误分层。

禁止静默失败：所有异常必须落到这三类之一，或显式向上抛出。
"""

from __future__ import annotations

from typing import Any


class PlatformError(Exception):
    """所有平台异常的基类。`code` 直接对应 API 错误响应中的 error.code。"""

    code = "PLATFORM_ERROR"
    http_status = 500

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        self.details = details

    def to_payload(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


class DomainError(PlatformError):
    """业务规则冲突，例如覆盖已发布计划、状态流转非法。"""

    code = "DOMAIN_ERROR"
    http_status = 409


class NotFoundError(PlatformError):
    code = "NOT_FOUND"
    http_status = 404


class ValidationError(PlatformError):
    code = "VALIDATION_ERROR"
    http_status = 422


class DataQualityError(PlatformError):
    """输入数据质量不满足算法要求，例如缺失比例超阈值。"""

    code = "DATA_QUALITY_ERROR"
    http_status = 422


class InfeasibleError(PlatformError):
    """优化问题不可行。必须携带冲突约束诊断，不允许只抛一句话。"""

    code = "INFEASIBLE"
    http_status = 422

    def __init__(self, message: str, conflicting_constraints: list[str], **details: Any) -> None:
        super().__init__(message, conflicting_constraints=conflicting_constraints, **details)


class ConstraintViolationError(PlatformError):
    """求解结果未通过独立约束校验器。此类错误意味着计划不得落库。"""

    code = "CONSTRAINT_VIOLATION"
    http_status = 500
