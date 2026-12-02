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
    # Simula el Forbidden que Telegram devuelve al escribir por privado a alguien que nunca
    # ha iniciado conversación con el bot. Solo afecta al envío dirigido a este chat_id.
    error_al_enviar_a: dict[int, Exception] = field(default_factory=dict)
    # Estado de pertenencia distinto por grupo, para probar a alguien que es miembro de unos
    # grupos y no de otros. Si un chat_id no está aquí, se usa `status_miembro`.
    status_por_chat: dict[int, str] = field(default_factory=dict)
    # Simula que `get_chat_member` falla para un grupo concreto (p. ej. el bot ya no está
    # ahí), sin afectar a la consulta de los demás grupos.
    error_get_chat_member_en: dict[int, Exception] = field(default_factory=dict)

    async def set_message_reaction(
        self, chat_id: int, message_id: int, reaction: Any, **_: Any
    ) -> bool:
        if self.error_al_reaccionar is not None:
            raise self.error_al_reaccionar
        self.reacciones.append((chat_id, message_id, str(reaction)))
        return True

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> None:
        if chat_id in self.error_al_enviar_a:
            raise self.error_al_enviar_a[chat_id]
        self.enviados.append((chat_id, text))
        self.parse_modes.append(kwargs.get("parse_mode"))

    async def get_chat_member(self, chat_id: int, user_id: int) -> Any:
        if chat_id in self.error_get_chat_member_en:
            raise self.error_get_chat_member_en[chat_id]
        estado = self.status_por_chat.get(chat_id, self.status_miembro)
        usuario = type("U", (), {"full_name": self.nombre_miembro})()
        return type("M", (), {"status": estado, "user": usuario})()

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
    message_id: int = 55, como_pie_de_foto: bool = False, chat_type: str = Chat.SUPERGROUP,
    language_code: str | None = None, editado: bool = False,
) -> Update:
    campos: dict[str, Any] = {"caption": texto} if como_pie_de_foto else {"text": texto}
    mensaje = Message(
        message_id=message_id,
        date=datetime.now(UTC),
        chat=Chat(id=chat_id, type=chat_type, title="Los del chupito"),
        from_user=User(
            id=user_id, first_name="Quien Sea", is_bot=es_bot, language_code=language_code
        ),
        **campos,
    )
    if editado:
        return Update(update_id=1, edited_message=mensaje)
    return Update(update_id=1, message=mensaje)
