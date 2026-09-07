import json
from pathlib import Path
from typing import Any, cast

from telegram import Chat
from telegram.error import Forbidden

from chupitobot.container import Services
from chupitobot.handlers.commands import cmd_help, cmd_olvidame, cmd_privacy

from .conftest import CHAT, BotFalso, ContextoFalso, hacer_update

_DIRECTORIO_I18N = Path(__file__).resolve().parents[2] / "src" / "chupitobot" / "i18n"


async def test_privacy_responde_con_el_texto_de_privacidad(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    await cmd_privacy(hacer_update("/privacy"), cast(Any, contexto))
    texto = bot.enviados[-1][1]
    assert "30" in texto
    assert "github.com/garridinsi/chupitobot" in texto


async def test_olvidame_borra_solo_las_filas_de_quien_lo_pide(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    servicio.counters.record(CHAT, [regla.id], user_id=9)
    await servicio.counters.flush()

    await cmd_olvidame(hacer_update("/olvidame", user_id=7), cast(Any, contexto))
    assert await servicio.counters.top_users(CHAT) == [(9, 1)]


async def test_olvidame_sin_volcar_no_resucita_su_fila_pero_conserva_las_demas(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Regresión del hallazgo crítico: pedir /olvidame justo después de decir la palabra
    (exactamente cuando alguien se ve en /marcador) no debe dejar que el volcado siguiente
    reinserte la fila que se acaba de borrar.
    """
    servicio, _ = servicios
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    servicio.counters.record(CHAT, [regla.id], user_id=9)
    # Sin flush a propósito.
    await cmd_olvidame(hacer_update("/olvidame", user_id=7), cast(Any, contexto))
    await servicio.counters.flush()
    assert await servicio.counters.top_users(CHAT) == [(9, 1)]


async def test_olvidame_sin_nada_que_borrar_lo_dice(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    await cmd_olvidame(hacer_update("/olvidame", user_id=7), cast(Any, contexto))
    assert bot.enviados


async def test_help_en_grupo_por_quien_no_es_admin_manda_un_solo_mensaje_publico(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    bot.status_miembro = "member"
    await cmd_help(hacer_update("/help"), cast(Any, contexto))
    assert len(bot.enviados) == 1
    chat_id, texto = bot.enviados[0]
    assert chat_id == CHAT
    assert "/config" not in texto


async def test_help_en_grupo_por_un_admin_manda_ayuda_publica_y_completa_por_privado(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    bot.status_miembro = "administrator"
    await cmd_help(hacer_update("/help", user_id=7), cast(Any, contexto))
    assert len(bot.enviados) == 2
    (chat_id_publico, texto_publico), (chat_id_privado, texto_privado) = bot.enviados
    assert chat_id_publico == CHAT
    assert "/config" not in texto_publico
    assert chat_id_privado == 7
    assert "/config" in texto_privado


async def test_help_en_grupo_por_admin_sin_privado_abierto_no_falla_ni_avisa_en_el_grupo(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """El doble de bot lanza Forbidden al intentar escribir por privado a alguien que nunca
    ha iniciado conversación con él. La ayuda pública ya se mandó, que es lo que importa: no
    debe propagarse la excepción ni aparecer nada extra en el grupo."""
    _, bot = servicios
    bot.status_miembro = "administrator"
    bot.error_al_enviar_a[7] = Forbidden("Forbidden: bot can't initiate conversation with a user")
    await cmd_help(hacer_update("/help", user_id=7), cast(Any, contexto))
    assert len(bot.enviados) == 1
    chat_id, texto = bot.enviados[0]
    assert chat_id == CHAT
    assert "/config" not in texto


async def test_help_en_privado_manda_la_ayuda_completa(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    await cmd_help(
        hacer_update("/help", chat_id=7, user_id=7, chat_type=Chat.PRIVATE),
        cast(Any, contexto),
    )
    assert len(bot.enviados) == 1
    chat_id, texto = bot.enviados[0]
    assert chat_id == 7
    assert "/config" in texto


def test_la_ayuda_publica_no_menciona_config_en_ningun_idioma() -> None:
    """Protege el motivo por el que existe esta tarea: si /config aparece en el texto
    público, Telegram lo vuelve pulsable y reproduce el ruido que se quería evitar."""
    for idioma in ("es", "en"):
        datos = json.loads((_DIRECTORIO_I18N / f"{idioma}.json").read_text(encoding="utf-8"))
        assert "/config" not in datos["help.texto"]
