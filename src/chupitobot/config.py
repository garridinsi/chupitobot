"""Lectura y validación del entorno. Este módulo no hace nada más."""

from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    bot_token: str
    database_url: str = "sqlite+aiosqlite:///./chupitobot.db"

    mode: Literal["polling", "webhook"] = "polling"
    webhook_url: str = ""
    webhook_listen: str = "0.0.0.0"  # dentro del contenedor es lo correcto
    webhook_port: int = 8080
    webhook_secret_token: str = ""

    log_level: str = "INFO"

    retention_days: int = 30
    counter_flush_interval_s: int = 10
    admin_cache_ttl_s: int = 60

    @model_validator(mode="after")
    def _webhook_necesita_url(self) -> Self:
        if self.mode == "webhook" and not self.webhook_url:
            raise ValueError("WEBHOOK_URL es obligatorio cuando MODE=webhook")
        return self
