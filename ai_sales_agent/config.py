"""Runtime configuration, overridable via environment variables."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Config:
    host: str = "127.0.0.1"
    port: int = 8765
    database_path: str = "ai_sales_agent.db"
    log_level: str = "INFO"
    api_key: str = ""  # optional; when set, /api/* requires X-API-Key
    business_start_hour: int = 9
    business_end_hour: int = 17

    def __post_init__(self) -> None:
        if not isinstance(self.host, str) or not self.host.strip():
            raise ValueError("host must be a non-empty string")
        if isinstance(self.port, bool) or not isinstance(self.port, int) \
                or not 0 <= self.port <= 65535:  # 0 = OS-assigned (tests)
            raise ValueError("port must be an integer between 0 and 65535")
        if not isinstance(self.database_path, str) or not self.database_path.strip():
            raise ValueError("database_path must be a non-empty string")
        if not isinstance(self.api_key, str):
            raise ValueError("api_key must be a string")
        if not isinstance(self.log_level, str) or self.log_level.upper() not in {
                "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"invalid log_level: {self.log_level!r}")
        object.__setattr__(self, "log_level", self.log_level.upper())
        if (isinstance(self.business_start_hour, bool)
                or isinstance(self.business_end_hour, bool)
                or not isinstance(self.business_start_hour, int)
                or not isinstance(self.business_end_hour, int)
                or not 0 <= self.business_start_hour < self.business_end_hour <= 24):
            raise ValueError("business hours must satisfy 0 <= start < end <= 24")

    def with_overrides(self, **overrides) -> "Config":
        """Copy with non-None overrides applied (CLI flags over env)."""
        return replace(self, **{k: v for k, v in overrides.items() if v is not None})

    @classmethod
    def from_env(cls) -> "Config":
        port_raw = os.environ.get("SALES_AGENT_PORT", "8765")
        try:
            port = int(port_raw)
        except ValueError as exc:
            raise ValueError(f"SALES_AGENT_PORT must be an integer, got {port_raw!r}") from exc
        if not 1 <= port <= 65535:
            raise ValueError("SALES_AGENT_PORT must be between 1 and 65535")
        hours = {}
        for env_name, field_name in (("SALES_AGENT_BUSINESS_START_HOUR", "business_start_hour"),
                                     ("SALES_AGENT_BUSINESS_END_HOUR", "business_end_hour")):
            if env_name in os.environ:
                try:
                    hours[field_name] = int(os.environ[env_name])
                except ValueError as exc:
                    raise ValueError(f"{env_name} must be an integer") from exc
        return cls(
            **hours,
            host=os.environ.get("SALES_AGENT_HOST", cls.host),
            port=port,
            database_path=os.environ.get("SALES_AGENT_DB", cls.database_path),
            log_level=os.environ.get("SALES_AGENT_LOG_LEVEL", cls.log_level).upper(),
            api_key=os.environ.get("SALES_AGENT_API_KEY", ""),
        )


def configure_logging(level: str = "INFO") -> logging.Logger:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    return logging.getLogger("ai_sales_agent")
