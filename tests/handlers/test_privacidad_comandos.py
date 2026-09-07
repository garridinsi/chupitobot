from typing import Any, cast

from chupitobot.container import Services
from chupitobot.handlers.commands import cmd_olvidame, cmd_privacy

from .conftest import CHAT, BotFalso, ContextoFalso, hacer_update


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


async def test_olvidame_sin_nada_que_borrar_lo_dice(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    await cmd_olvidame(hacer_update("/olvidame", user_id=7), cast(Any, contexto))
    assert bot.enviados
