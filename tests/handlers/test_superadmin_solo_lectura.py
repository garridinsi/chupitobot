"""El test que más importa del superadministrador: por mucho que ejerza la lectura ampliada
del panel (`handlers/panel/menu.py`), ningún camino de escritura debe abrirse para él.

`_puede()` en `handlers/panel/rules.py` y en `handlers/panel/settings.py` no sabe que existe
la figura de superadministrador: sigue preguntando únicamente `is_admin(..., fresh=True)`, así
que un superadministrador que fabrique a mano un `callback_data` de escritura sobre un grupo
del que no es administrador de verdad debe ser rechazado exactamente igual que cualquier otra
persona, sin cambiar nada en la base de datos.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import CallbackQuery, Chat, Message, Update, User

from chupitobot.config import Settings
from chupitobot.container import Services
from chupitobot.handlers.panel.rules import on_callback_reglas
from chupitobot.handlers.panel.settings import on_callback_ajustes
from chupitobot.i18n import t
from chupitobot.matching.cooldown import CooldownTracker
from chupitobot.services.admins import AdminService
from chupitobot.services.counters import CounterService
from chupitobot.services.rules import RuleService

from .conftest import CHAT, AplicacionFalsa, BotFalso

USUARIO = User(id=7, first_name="Quien Sea", is_bot=False, language_code="es")


@dataclass
class BotDeCallback(BotFalso):
    """Amplía el bot falso compartido con lo mínimo que necesitan estos callbacks:
    responder a `answer()` y a `get_chat` (usado por `emojis_permitidos_en`).
    """

    async def get_chat(self, chat_id: int) -> Any:
        return type("C", (), {"available_reactions": None})()

    async def answer_callback_query(self, callback_query_id: str, **kwargs: Any) -> bool:
        return True


@dataclass
class ContextoConEstado:
    bot: BotDeCallback
    application: AplicacionFalsa
    user_data: dict[str, Any] = field(default_factory=dict)


@pytest.fixture
async def servicios_superadmin(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[Services, BotDeCallback]:
    """Igual que la fixture común, pero con `SUPER_ADMIN_IDS=7`: el usuario 7 es
    superadministrador Y, en cada test, se le retira la administración real del grupo con
    `bot.status_miembro = "member"` antes de intentar la escritura.
    """
    bot = BotDeCallback()
    reglas = RuleService(session_factory)
    await reglas.ensure_group(CHAT, "Los del chupito")
    servicios = Services(
        settings=Settings(bot_token="x:y", super_admin_ids="7", _env_file=None),
        rules=reglas,
        counters=CounterService(session_factory),
        admins=AdminService(session_factory, bot),  # type: ignore[arg-type]
        cooldowns=CooldownTracker(),
    )
    return servicios, bot


@pytest.fixture
def contexto(servicios_superadmin: tuple[Services, BotDeCallback]) -> ContextoConEstado:
    servicio, bot = servicios_superadmin
    return ContextoConEstado(bot=bot, application=AplicacionFalsa(servicio))


def update_callback(data: str, bot: Any) -> Update:
    mensaje = Message(
        message_id=1, date=datetime.now(UTC),
        chat=Chat(id=7, type=Chat.PRIVATE), from_user=USUARIO, text="x",
    )
    consulta = CallbackQuery(
        id="1", from_user=USUARIO, chat_instance="ci", data=data, message=mensaje
    )
    consulta.set_bot(bot)
    return Update(update_id=1, callback_query=consulta)


async def test_superadmin_no_puede_anadir_una_palabra_en_grupo_ajeno(
    servicios_superadmin: tuple[Services, BotDeCallback], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios_superadmin
    bot.status_miembro = "member"  # 7 no es admin real de CHAT
    contexto.user_data = {}

    await on_callback_reglas(update_callback(f"add:{CHAT}", bot), cast(Any, contexto))

    assert "esperando" not in contexto.user_data
    assert await servicio.rules.list_rules(CHAT) == []


async def test_superadmin_no_puede_borrar_una_regla_de_grupo_ajeno(
    servicios_superadmin: tuple[Services, BotDeCallback], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios_superadmin
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.status_miembro = "member"
    contexto.user_data = {}

    await on_callback_reglas(update_callback(f"del:{regla.id}", bot), cast(Any, contexto))

    assert [r.id for r in await servicio.rules.list_rules(CHAT)] == [regla.id]


async def test_superadmin_no_puede_subir_una_regla_de_grupo_ajeno(
    servicios_superadmin: tuple[Services, BotDeCallback], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios_superadmin
    r1 = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    r2 = await servicio.rules.add_rule(CHAT, "vino", "🍾")
    orden_antes = [r.id for r in await servicio.rules.list_rules(CHAT)]
    bot.status_miembro = "member"
    contexto.user_data = {}

    await on_callback_reglas(update_callback(f"up:{r2.id}", bot), cast(Any, contexto))

    orden_despues = [r.id for r in await servicio.rules.list_rules(CHAT)]
    assert orden_despues == orden_antes
    assert [r1.id, r2.id] == orden_antes  # sanity: de verdad había algo que reordenar


async def test_superadmin_no_puede_bajar_una_regla_de_grupo_ajeno(
    servicios_superadmin: tuple[Services, BotDeCallback], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios_superadmin
    r1 = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.add_rule(CHAT, "vino", "🍾")
    orden_antes = [r.id for r in await servicio.rules.list_rules(CHAT)]
    bot.status_miembro = "member"
    contexto.user_data = {}

    await on_callback_reglas(update_callback(f"dn:{r1.id}", bot), cast(Any, contexto))

    orden_despues = [r.id for r in await servicio.rules.list_rules(CHAT)]
    assert orden_despues == orden_antes


async def test_superadmin_no_puede_abrir_el_selector_de_emoji_de_grupo_ajeno(
    servicios_superadmin: tuple[Services, BotDeCallback], contexto: ContextoConEstado
) -> None:
    """`edem:` en sí mismo no muta nada (solo abre el teclado de emojis; la mutación real
    llega después con `sem:`), pero sigue siendo un `callback_data` de escritura que debe
    pasar por `_puede()`: sin él, cualquiera podría sondear qué reglas tiene un grupo ajeno
    a través del propio flujo de edición. Se afirma sobre el mensaje que se envía, que es la
    señal real de que `_puede()` cortó aquí, ya que el estado en base de datos no cambia lo
    haga o no.
    """
    servicio, bot = servicios_superadmin
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.status_miembro = "member"
    contexto.user_data = {}

    await on_callback_reglas(update_callback(f"edem:{regla.id}", bot), cast(Any, contexto))

    assert bot.enviados[-1][1] == t("panel.no_eres_admin", "es")
    reglas = await servicio.rules.list_rules(CHAT)
    assert reglas[0].emoji == "🍾"


async def test_superadmin_no_puede_completar_el_cambio_de_emoji_de_grupo_ajeno(
    servicios_superadmin: tuple[Services, BotDeCallback], contexto: ContextoConEstado
) -> None:
    """La mutación real de `edem:` llega por `sem:{rule_id}:{indice}` (`_cambiar_emoji`).
    Aquí sí hay una escritura que comprobar contra la base de datos.
    """
    servicio, bot = servicios_superadmin
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.status_miembro = "member"
    contexto.user_data = {}

    await on_callback_reglas(update_callback(f"sem:{regla.id}:0", bot), cast(Any, contexto))

    reglas = await servicio.rules.list_rules(CHAT)
    assert reglas[0].emoji == "🍾"


async def test_superadmin_no_puede_cambiar_el_cooldown_de_grupo_ajeno(
    servicios_superadmin: tuple[Services, BotDeCallback], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios_superadmin
    bot.status_miembro = "member"

    await on_callback_ajustes(update_callback(f"cd:{CHAT}:300", bot), cast(Any, contexto))

    config = servicio.rules.get(CHAT)
    assert config is not None and config.default_cooldown_s == 0


async def test_superadmin_no_puede_activar_el_ranking_de_grupo_ajeno(
    servicios_superadmin: tuple[Services, BotDeCallback], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios_superadmin
    bot.status_miembro = "member"

    await on_callback_ajustes(update_callback(f"rank:{CHAT}:1", bot), cast(Any, contexto))

    config = servicio.rules.get(CHAT)
    assert config is not None and config.ranking_enabled is False


async def test_superadmin_no_puede_borrar_los_datos_de_grupo_ajeno(
    servicios_superadmin: tuple[Services, BotDeCallback], contexto: ContextoConEstado
) -> None:
    servicio, bot = servicios_superadmin
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.status_miembro = "member"

    await on_callback_ajustes(update_callback(f"wipe:{CHAT}:si", bot), cast(Any, contexto))

    assert servicio.rules.get(CHAT) is not None
    assert await servicio.rules.list_rules(CHAT) != []
