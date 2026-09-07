"""Contenedor de servicios. Se guarda en `application.bot_data` y se lee desde los handlers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from chupitobot.config import Settings
    from chupitobot.matching.cooldown import CooldownTracker
    from chupitobot.services.admins import AdminService
    from chupitobot.services.counters import CounterService
    from chupitobot.services.rules import RuleService

CLAVE = "services"


@dataclass(slots=True)
class Services:
    settings: Settings
    rules: RuleService
    counters: CounterService
    admins: AdminService
    cooldowns: CooldownTracker


def services(context: Any) -> Services:
    return cast("Services", context.application.bot_data[CLAVE])
