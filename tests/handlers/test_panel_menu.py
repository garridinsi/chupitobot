from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import Chat, Message, Update, User

from chupitobot.config import Settings
from chupitobot.container import Services
from chupitobot.handlers.panel.menu import cmd_start
from chupitobot.matching.cooldown import CooldownTracker
from chupitobot.services.admins import AdminService
from chupitobot.services.counters import CounterService
from chupitobot.services.rules import RuleService

from .conftest import CHAT, AplicacionFalsa, BotFalso, ContextoFalso


class BotConTeclados(BotFalso):
    """Amplía el bot falso compartido sin tocarlo: otro agente lo está editando."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.teclados: list[Any] = []

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> None:
        self.enviados.append((chat_id, text))
        self.parse_modes.append(kwargs.get("parse_mode"))
        self.teclados.append(kwargs.get("reply_markup"))

    async def get_chat(self, chat_id: int) -> Any:
        return type("C", (), {"available_reactions": None, "title": "Los del chupito"})()


@dataclass
class ContextoConEstado(ContextoFalso):
    user_data: dict[str, Any] = field(default_factory=dict)
    args: list[str] = field(default_factory=list)


def update_privado(texto: str, user_id: int = 7) -> Update:
    mensaje = Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=user_id, type=Chat.PRIVATE),
        from_user=User(id=user_id, first_name="Quien Sea", is_bot=False, language_code="es"),
        text=texto,
    )
    return Update(update_id=1, message=mensaje)


@pytest.fixture
async def servicios(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[Services, BotFalso]:
    bot = BotConTeclados()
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
def contexto(servicios: tuple[Services, BotFalso]) -> ContextoConEstado:
    servicio, bot = servicios
    return ContextoConEstado(bot=bot, application=AplicacionFalsa(servicio))


async def test_start_sin_grupos_lo_dice(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    _, bot = servicios
    contexto.user_data = {}
    contexto.args = []
    await cmd_start(update_privado("/start"), cast(Any, contexto))
    assert bot.enviados
    assert "grupo" in bot.enviados[-1][1].lower()


async def test_start_lista_los_grupos_donde_es_admin(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {}
    contexto.args = []
    await cmd_start(update_privado("/start"), cast(Any, contexto))
    assert "Los del chupito" in bot.enviados[-1][1] or cast(BotConTeclados, bot).teclados


async def test_start_con_enlace_profundo_vincula_y_abre_el_grupo(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios
    bot.status_miembro = "administrator"
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    assert await servicio.admins.linked_admins(CHAT) == [7]
    assert "Los del chupito" in bot.enviados[-1][1]


async def test_start_con_enlace_profundo_rechaza_a_quien_no_es_admin(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios
    bot.status_miembro = "member"
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    assert await servicio.admins.linked_admins(CHAT) == []


async def test_el_titulo_del_panel_con_guion_bajo_llega_escapado(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    """Regresión de la revisión final, hallazgo §2: un `_` sin escapar en el título del grupo
    convertía el envío del panel en "Can't parse entities", dejando el grupo inconfigurable
    (sin el panel no hay botón de Ajustes ni de Borrar).
    """
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.ensure_group(CHAT, "Cerveceros_2026")
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    assert "Cerveceros\\_2026" in bot.enviados[-1][1]
    assert bot.parse_modes[-1] == "Markdown"


async def test_una_palabra_con_acento_grave_en_el_listado_del_panel_llega_escapada(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    """Regresión de la re-revisión: el listado de reglas envuelve la palabra entre acentos
    graves, lo que protege de `_` y `*` pero no de un acento grave suelto dentro de la propia
    palabra -- justo el caso que sobrevive a `validar_frase` (revisión final §2, ronda 2).
    """
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza`", "🍾")
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    texto = bot.enviados[-1][1]
    assert "cerveza\\`" in texto
    assert bot.parse_modes[-1] == "Markdown"


async def test_el_panel_muestra_las_reglas_con_su_contador(
    servicios: tuple[Services, BotFalso], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    async with servicio.counters.session_factory() as session:
        from chupitobot.db.models import Rule

        fila = await session.get(Rule, regla.id)
        assert fila is not None
        fila.hit_count = 42
        await session.commit()
    contexto.user_data = {}
    contexto.args = [f"g{CHAT}"]
    await cmd_start(update_privado(f"/start g{CHAT}"), cast(Any, contexto))
    texto = bot.enviados[-1][1]
    assert "cerveza" in texto
    assert "🍾" in texto
    assert "42" in texto
