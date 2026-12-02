"""Contenedor de servicios. Se guarda en `application.bot_data` y se lee desde los handlers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from chupitobot.matching.counted import CountedMessages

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
    counted: CountedMessages = field(default_factory=CountedMessages)


def services(context: Any) -> Services:
    return cast("Services", context.application.bot_data[CLAVE])
