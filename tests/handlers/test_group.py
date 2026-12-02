import logging
from typing import Any, cast
from unittest.mock import Mock

import pytest
from telegram.error import BadRequest, Forbidden, RetryAfter

from chupitobot.container import Services
from chupitobot.handlers.group import on_group_message
from chupitobot.matching.matcher import RuleIndex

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


async def test_un_grupo_sin_configurar_no_llega_a_normalizar_ni_a_comparar(
    servicios: tuple[Services, BotFalso],
    contexto: ContextoFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No basta con no reaccionar: debe cortar antes de tocar el texto en absoluto."""
    _, bot = servicios
    normaliza = Mock()
    casa = Mock()
    monkeypatch.setattr("chupitobot.handlers.group.normalize_tokens", normaliza)
    monkeypatch.setattr(RuleIndex, "match", casa)

    await on_group_message(hacer_update("cerveza", chat_id=-42), cast(Any, contexto))

    assert bot.reacciones == []
    normaliza.assert_not_called()
    casa.assert_not_called()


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
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.add_rule(CHAT, "chupito", "🥴")
    await on_group_message(hacer_update("cerveza y chupito"), cast(Any, contexto))
    await servicio.counters.flush()
    assert sorted(await servicio.counters.top_rules(CHAT)) == sorted(
        [("cerveza", "🍾", 1), ("chupito", "🥴", 1)]
    )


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


async def test_el_cooldown_es_por_persona_dos_usuarios_distintos_reaccionan_los_dos(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """El cooldown frena a una persona repitiendo la palabra, no a un grupo animado: cinco
    personas distintas diciéndola deben reaccionar las cinco, no solo la primera."""
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_cooldown(CHAT, 600)
    await on_group_message(
        hacer_update("cerveza", message_id=1, user_id=7), cast(Any, contexto)
    )
    await on_group_message(
        hacer_update("cerveza", message_id=2, user_id=8), cast(Any, contexto)
    )
    assert bot.reacciones == [(CHAT, 1, "🍾"), (CHAT, 2, "🍾")]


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
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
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


async def test_un_marcador_desconocido_registra_el_texto_del_error(
    servicios: tuple[Services, BotFalso],
    contexto: ContextoFalso,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Regresión de la revisión final, hallazgo §5: antes solo se registraba el tipo de la
    excepción, así que un marcador nuevo de Telegram era invisible en el log y el ROADMAP no
    se podía cumplir ("vigilar los logger.warning en producción y ampliar los marcadores").
    El texto lo redacta Telegram (es un `BadRequest`), no contenido de chat.
    """
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.error_al_reaccionar = BadRequest("Message to react not found")
    with caplog.at_level(logging.WARNING):
        await on_group_message(hacer_update("cerveza"), cast(Any, contexto))
    assert "Message to react not found" in caplog.text


async def test_demasiadas_reacciones_en_el_mensaje_no_desactiva_la_regla(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """REACTIONS_TOO_MANY contiene la subcadena "reaction", pero significa justo lo
    contrario a "este emoji no vale aquí": el mensaje se ha hecho tan popular que ha agotado
    el cupo de reacciones distintas entre todos los miembros. Eso no es culpa de la regla."""
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.admins.link(CHAT, 7)
    bot.error_al_reaccionar = BadRequest("Bad Request: REACTIONS_TOO_MANY")
    await on_group_message(hacer_update("cerveza"), cast(Any, contexto))
    reglas = await servicio.rules.list_rules(CHAT)
    assert reglas[0].enabled is True
    assert bot.enviados == []


async def test_reaction_invalid_desactiva_la_regla_y_avisa_al_admin(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.admins.link(CHAT, 7)
    bot.error_al_reaccionar = BadRequest("Bad Request: REACTION_INVALID")
    await on_group_message(hacer_update("cerveza"), cast(Any, contexto))
    reglas = await servicio.rules.list_rules(CHAT)
    assert reglas[0].enabled is False
    assert reglas[0].disabled_reason == "emoji_no_permitido_en_el_grupo"
    assert [destino for destino, _ in bot.enviados] == [7]


async def test_retry_after_no_desactiva_la_regla_ni_marca_cooldown(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """El 429 es transitorio: no debe desactivar la regla, avisar a nadie, ni marcar el
    cooldown (marcarlo silenciaría la regla en el siguiente mensaje sin motivo)."""
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_cooldown(CHAT, 60)
    bot.error_al_reaccionar = RetryAfter(5)
    await on_group_message(hacer_update("cerveza", message_id=1), cast(Any, contexto))

    reglas = await servicio.rules.list_rules(CHAT)
    assert reglas[0].enabled is True
    assert bot.enviados == []
    assert bot.reacciones == []

    bot.error_al_reaccionar = None
    await on_group_message(hacer_update("cerveza", message_id=2), cast(Any, contexto))
    assert bot.reacciones == [(CHAT, 2, "🍾")]


async def test_el_log_de_retry_after_se_distingue_de_otros_telegram_error(
    servicios: tuple[Services, BotFalso],
    contexto: ContextoFalso,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Tarea 21: con AIORateLimiter puesto (30/s global, 20/min por grupo) y 3 reintentos,
    un RetryAfter que aun así llegue hasta aquí ya no es ruido de fondo: significa que ni el
    espaciado ni los reintentos han bastado, es decir, un grupo excepcionalmente activo. El
    aviso debe decirlo, no confundirse con el genérico de cualquier otro TelegramError."""
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.error_al_reaccionar = RetryAfter(5)
    with caplog.at_level(logging.WARNING):
        await on_group_message(hacer_update("cerveza"), cast(Any, contexto))

    mensaje = caplog.text
    assert "RetryAfter" in mensaje
    assert "límite de ritmo" in mensaje.lower()


async def test_forbidden_no_desactiva_la_regla_ni_marca_cooldown(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_cooldown(CHAT, 60)
    bot.error_al_reaccionar = Forbidden("bot was blocked")
    await on_group_message(hacer_update("cerveza", message_id=1), cast(Any, contexto))

    reglas = await servicio.rules.list_rules(CHAT)
    assert reglas[0].enabled is True
    assert bot.enviados == []
    assert bot.reacciones == []

    bot.error_al_reaccionar = None
    await on_group_message(hacer_update("cerveza", message_id=2), cast(Any, contexto))
    assert bot.reacciones == [(CHAT, 2, "🍾")]


async def test_linked_admins_excluye_a_quien_dejo_de_ser_admin(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Cubre el arreglo de AdminService.linked_admins: sin el filtro por is_admin, a
    alguien degradado le seguiría llegando el título del grupo y las frases de sus reglas."""
    servicio, bot = servicios
    await servicio.admins.link(CHAT, 7)
    assert await servicio.admins.linked_admins(CHAT) == [7]

    bot.status_miembro = "member"
    servicio.admins.invalidate_user(7)  # simula que ha pasado el minuto de caché
    assert await servicio.admins.linked_admins(CHAT) == []


async def test_una_edicion_que_añade_la_palabra_hace_saltar_la_reaccion(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await on_group_message(hacer_update("una cerv"), cast(Any, contexto))
    assert bot.reacciones == []
    await on_group_message(hacer_update("una cerveza", editado=True), cast(Any, contexto))
    assert bot.reacciones == [(CHAT, 55, "🍾")]


async def test_editar_un_mensaje_ya_contado_no_vuelve_a_contar(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await on_group_message(hacer_update("una cerveza"), cast(Any, contexto))
    for _ in range(3):
        await on_group_message(hacer_update("otra cerveza", editado=True), cast(Any, contexto))
    assert len(bot.reacciones) == 1
    assert servicio.counted.ya_conto(CHAT, 55)


async def test_varias_ediciones_que_aciertan_cuentan_una_sola_vez(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await on_group_message(hacer_update("nada"), cast(Any, contexto))
    for _ in range(5):
        await on_group_message(hacer_update("cerveza", editado=True), cast(Any, contexto))
    assert len(bot.reacciones) == 1
