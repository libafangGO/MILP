"""平台配置。

配置全部经环境变量注入，密钥不得写入仓库。见 .env.example。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, RedisDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from energy_core.clock import ClockMode

# 生产与演示用 PostgreSQL；SQLite 仅供单元与契约测试使用
_SUPPORTED_DB_SCHEMES = ("postgresql+psycopg://", "postgresql://", "sqlite:///", "sqlite://")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="ENERGY_",
        extra="ignore",
    )

    environment: Literal["dev", "test", "demo"] = "dev"
    debug: bool = False

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    database_url: str = "postgresql+psycopg://energy:energy@localhost:15432/energy"
    redis_url: RedisDsn = Field(default="redis://localhost:16379/0")  # type: ignore[assignment]

    log_level: str = "INFO"
    log_json: bool = True

    clock_mode: ClockMode = ClockMode.REAL
    clock_start: str = "2026-01-01T00:00:00+01:00"
    clock_speed: float = 1.0
    intraday_rolling_enabled: bool = False
    intraday_scheduler_poll_seconds: float = Field(default=5.0, gt=0.0, le=60.0)

    default_park_id: str = "park_demo_001"

    # 时序查询最大跨度，防止一次拉全表
    telemetry_max_span_days: int = 90

    @field_validator("database_url")
    @classmethod
    def _check_scheme(cls, value: str) -> str:
        if not value.startswith(_SUPPORTED_DB_SCHEMES):
            raise ValueError(f"不支持的数据库地址：{value}，支持 {_SUPPORTED_DB_SCHEMES}")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
