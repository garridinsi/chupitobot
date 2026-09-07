from datetime import UTC, datetime
from typing import Any, cast

from telegram import CallbackQuery, Chat, Message, Update, User

from chupitobot.container import Services
from chupitobot.handlers.panel.settings import on_callback_ajustes

from .conftest import CHAT, BotFalso, ContextoFalso

USUARIO = User(id=7, first_name="Quien Sea", is_bot=False, language_code="es")


class _BotParaResponderCallback:
    """Solo lo que necesita `CallbackQuery.answer()` para no reventar sin un bot real."""

    async def answer_callback_query(self, *args: Any, **kwargs: Any) -> bool:
        return True


def update_callback(data: str) -> Update:
    """Ayudante propio: no se importa el de `test_panel_reglas.py`, que edita otro agente."""
    mensaje = Message(
        message_id=1, date=datetime.now(UTC),
        chat=Chat(id=7, type=Chat.PRIVATE), from_user=USUARIO, text="x",
    )
    consulta = CallbackQuery(
        id="1", from_user=USUARIO, chat_instance="ci", data=data, message=mensaje
    )
    consulta.set_bot(cast(Any, _BotParaResponderCallback()))
    return Update(update_id=1, callback_query=consulta)


async def test_activar_el_ranking_lo_anuncia_en_el_grupo(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"rank:{CHAT}:1"), cast(Any, contexto))
    config = servicio.rules.get(CHAT)
    assert config is not None and config.ranking_enabled is True
    # El aviso al grupo no es cortesía: es el requisito de transparencia del spec §8.
    assert any(destino == CHAT for destino, _ in bot.enviados)


async def test_desactivar_el_ranking_borra_los_datos_de_personas(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    await servicio.counters.flush()
    assert await servicio.counters.top_users(CHAT) == [(7, 1)]

    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"rank:{CHAT}:0"), cast(Any, contexto))
    assert await servicio.counters.top_users(CHAT) == []


async def test_cambiar_el_cooldown(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"cd:{CHAT}:60"), cast(Any, contexto))
    config = servicio.rules.get(CHAT)
    assert config is not None and config.default_cooldown_s == 60


async def test_borrar_todos_los_datos_del_grupo(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.admins.link(CHAT, 7)
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"wipe:{CHAT}:si"), cast(Any, contexto))
    assert servicio.rules.get(CHAT) is None
    assert await servicio.rules.list_rules(CHAT) == []


async def test_quien_no_es_admin_no_puede_tocar_los_ajustes(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    bot.status_miembro = "member"
    contexto.user_data = {}
    await on_callback_ajustes(update_callback(f"rank:{CHAT}:1"), cast(Any, contexto))
    config = servicio.rules.get(CHAT)
    assert config is not None and config.ranking_enabled is False
