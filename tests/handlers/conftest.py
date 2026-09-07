from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import Chat, Message, Update, User

from chupitobot.config import Settings
from chupitobot.container import CLAVE, Services
from chupitobot.matching.cooldown import CooldownTracker
from chupitobot.services.admins import AdminService
from chupitobot.services.counters import CounterService
from chupitobot.services.rules import RuleService

CHAT = -1001234567890


@dataclass
class BotFalso:
    """Solo los métodos que tocan los handlers. Registra las llamadas para poder afirmar."""

    reacciones: list[tuple[int, int, str]] = field(default_factory=list)
    enviados: list[tuple[int, str]] = field(default_factory=list)
    # Alineada por índice con `enviados`: qué `parse_mode` llevó cada envío. Antes de esto
    # ningún test podía cazar la clase entera de fallo de la revisión final §2 (un `_` en un
    # título o nombre rompiendo `parse_mode="Markdown"`), porque los dobles de bot se tragaban
    # `parse_mode` dentro de `**kwargs`.
    parse_modes: list[str | None] = field(default_factory=list)
    error_al_reaccionar: Exception | None = None
    status_miembro: str = "administrator"
    nombre_miembro: str = "Quien Sea"

    async def set_message_reaction(
        self, chat_id: int, message_id: int, reaction: Any, **_: Any
    ) -> bool:
        if self.error_al_reaccionar is not None:
            raise self.error_al_reaccionar
        self.reacciones.append((chat_id, message_id, str(reaction)))
        return True

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> None:
        self.enviados.append((chat_id, text))
        self.parse_modes.append(kwargs.get("parse_mode"))

    async def get_chat_member(self, chat_id: int, user_id: int) -> Any:
        usuario = type("U", (), {"full_name": self.nombre_miembro})()
        return type("M", (), {"status": self.status_miembro, "user": usuario})()

    async def get_me(self) -> Any:
        return type("U", (), {"username": "ChupitoBot"})()


class AplicacionFalsa:
    def __init__(self, servicios: Services) -> None:
        self.bot_data: dict[str, Any] = {CLAVE: servicios}


@dataclass
class ContextoFalso:
    bot: BotFalso
    application: AplicacionFalsa


@pytest.fixture
async def servicios(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[Services, BotFalso]:
    bot = BotFalso()
    reglas = RuleService(session_factory)
    await reglas.ensure_group(CHAT, "Los del chupito")
    servicios = Services(
        settings=Settings(bot_token="x:y", _env_file=None),
        rules=reglas,
        counters=CounterService(session_factory),
        admins=AdminService(session_factory, bot),  # type: ignore[arg-type]
        cooldowns=CooldownTracker(),
    )
    return servicios, bot


@pytest.fixture
def contexto(servicios: tuple[Services, BotFalso]) -> ContextoFalso:
    servicio, bot = servicios
    return ContextoFalso(bot=bot, application=AplicacionFalsa(servicio))


def hacer_update(
    texto: str, *, chat_id: int = CHAT, user_id: int = 7, es_bot: bool = False,
    message_id: int = 55, como_pie_de_foto: bool = False,
) -> Update:
    campos: dict[str, Any] = {"caption": texto} if como_pie_de_foto else {"text": texto}
    mensaje = Message(
        message_id=message_id,
        date=datetime.now(UTC),
        chat=Chat(id=chat_id, type=Chat.SUPERGROUP, title="Los del chupito"),
        from_user=User(id=user_id, first_name="Quien Sea", is_bot=es_bot),
        **campos,
    )
    return Update(update_id=1, message=mensaje)
