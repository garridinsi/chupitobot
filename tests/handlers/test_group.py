from typing import Any, cast

from telegram.error import BadRequest

from chupitobot.container import Services
from chupitobot.handlers.group import on_group_message

from .conftest import CHAT, BotFalso, ContextoFalso, hacer_update


async def test_reacciona_cuando_la_palabra_aparece(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await on_group_message(hacer_update("Me tomaría una cerveza"), cast(Any, contexto))
    assert bot.reacciones == [(CHAT, 55, "🍾")]


async def test_no_reacciona_si_no_aparece(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await on_group_message(hacer_update("Me tomaría un agua"), cast(Any, contexto))
    assert bot.reacciones == []


async def test_no_reacciona_a_palabras_parciales(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await on_group_message(hacer_update("dos cervezas"), cast(Any, contexto))
    assert bot.reacciones == []


async def test_reacciona_al_pie_de_una_foto(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await on_group_message(
        hacer_update("esto pide cerveza", como_pie_de_foto=True), cast(Any, contexto)
    )
    assert bot.reacciones == [(CHAT, 55, "🍾")]


async def test_ignora_los_mensajes_de_otros_bots(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await on_group_message(hacer_update("cerveza", es_bot=True), cast(Any, contexto))
    assert bot.reacciones == []


async def test_un_grupo_sin_configurar_no_cuesta_nada(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    await on_group_message(hacer_update("cerveza", chat_id=-42), cast(Any, contexto))
    assert bot.reacciones == []


async def test_solo_reacciona_una_vez_aunque_casen_dos_reglas(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.add_rule(CHAT, "chupito", "🥴")
    await on_group_message(hacer_update("cerveza y chupito"), cast(Any, contexto))
    assert bot.reacciones == [(CHAT, 55, "🍾")]


async def test_cuenta_las_dos_reglas_aunque_solo_reaccione_una(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    a = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    b = await servicio.rules.add_rule(CHAT, "chupito", "🥴")
    await on_group_message(hacer_update("cerveza y chupito"), cast(Any, contexto))
    await servicio.counters.flush()
    assert sorted(await servicio.counters.top_rules(CHAT)) == sorted(
        [("cerveza", "🍾", 1), ("chupito", "🥴", 1)]
    )
    assert {a.id, b.id}


async def test_el_cooldown_impide_la_segunda_reaccion_pero_no_el_recuento(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_cooldown(CHAT, 60)
    await on_group_message(hacer_update("cerveza", message_id=1), cast(Any, contexto))
    await on_group_message(hacer_update("cerveza", message_id=2), cast(Any, contexto))
    assert bot.reacciones == [(CHAT, 1, "🍾")]
    await servicio.counters.flush()
    assert await servicio.counters.top_rules(CHAT) == [("cerveza", "🍾", 2)]


async def test_sin_ranking_no_se_guarda_quien_lo_dijo(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await on_group_message(hacer_update("cerveza", user_id=7), cast(Any, contexto))
    await servicio.counters.flush()
    assert await servicio.counters.top_users(CHAT) == []


async def test_con_ranking_se_guarda_quien_lo_dijo(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    await on_group_message(hacer_update("cerveza", user_id=7), cast(Any, contexto))
    await servicio.counters.flush()
    assert await servicio.counters.top_users(CHAT) == [(7, 1)]


async def test_un_emoji_rechazado_por_el_grupo_desactiva_la_regla_y_avisa_al_admin(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.admins.link(CHAT, 7)
    bot.error_al_reaccionar = BadRequest("Reaction is not allowed in the chat")
    await on_group_message(hacer_update("cerveza"), cast(Any, contexto))

    config = servicio.rules.get(CHAT)
    assert config is not None
    assert config.index.match(["cerveza"]) == []
    reglas = await servicio.rules.list_rules(CHAT)
    assert reglas[0].enabled is False
    assert reglas[0].disabled_reason == "emoji_no_permitido_en_el_grupo"
    assert [destino for destino, _ in bot.enviados] == [7]
    assert regla.id


async def test_otros_errores_de_telegram_no_desactivan_la_regla(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.error_al_reaccionar = BadRequest("Message to react not found")
    await on_group_message(hacer_update("cerveza"), cast(Any, contexto))
    reglas = await servicio.rules.list_rules(CHAT)
    assert reglas[0].enabled is True
    assert bot.enviados == []
