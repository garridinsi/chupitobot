"""Lectura y validación del entorno. Este módulo no hace nada más."""

import logging
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


def _parse_super_admin_ids(raw: str) -> frozenset[int]:
    """Tolerante a espacios y a entradas vacías (`"1, 2,,3"`); una entrada no numérica hace
    fallar la conversión con un mensaje claro en vez de descartarla en silencio.
    """
    ids: set[int] = set()
    for trozo in raw.split(","):
        trozo = trozo.strip()
        if not trozo:
            continue
        try:
            ids.add(int(trozo))
        except ValueError as error:
            raise ValueError(
                f"SUPER_ADMIN_IDS contiene una entrada no numérica: {trozo!r}. "
                "Debe ser una lista de identificadores numéricos separados por comas."
            ) from error
    return frozenset(ids)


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

    # Vacío por defecto: quien se self-hostee el bot no tiene superadministrador salvo que lo
    # pida explícitamente. Identificadores numéricos de Telegram separados por comas.
    super_admin_ids: str = ""

    @property
    def super_admin_id_set(self) -> frozenset[int]:
        return _parse_super_admin_ids(self.super_admin_ids)

    def es_super_admin(self, user_id: int) -> bool:
        """Único punto del código que responde a "¿es esta persona superadministradora?".

        El resto del código pregunta aquí, para que no haya varios sitios comparando listas
        por su cuenta.
        """
        return user_id in self.super_admin_id_set

    @model_validator(mode="after")
    def _valida_super_admin_ids(self) -> Self:
        # Falla el arranque con un mensaje claro ante una entrada no numérica, en vez de
        # ignorarla en silencio: un id mal escrito no debe convertirse en "nadie es
        # superadministrador" sin que nadie se entere.
        _parse_super_admin_ids(self.super_admin_ids)
        return self

    @model_validator(mode="after")
    def _webhook_necesita_url(self) -> Self:
        if self.mode == "webhook" and not self.webhook_url:
            raise ValueError("WEBHOOK_URL es obligatorio cuando MODE=webhook")
        return self

    @model_validator(mode="after")
    def _avisa_si_el_webhook_no_tiene_secreto(self) -> Self:
        # Aviso, no error: arrancar sin el secreto es inseguro pero no debe impedir levantar
        # el proceso. Sin `WEBHOOK_SECRET_TOKEN`, Telegram no valida quién llama a la URL del
        # webhook, y con ella cualquiera puede inyectar updates falsos (revisión final §4).
        if self.mode == "webhook" and not self.webhook_secret_token:
            logger.warning(
                "MODE=webhook sin WEBHOOK_SECRET_TOKEN: cualquiera que descubra la URL del "
                "webhook puede hacerse pasar por Telegram e inyectar updates falsos."
            )
        return self
