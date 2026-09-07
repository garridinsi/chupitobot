from typing import Any, cast

from chupitobot.container import Services
from chupitobot.handlers.scoreboard import cmd_marcador

from .conftest import CHAT, BotFalso, ContextoFalso, hacer_update


async def test_un_grupo_sin_datos_lo_dice(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    _, bot = servicios
    await cmd_marcador(hacer_update("/marcador"), cast(Any, contexto))
    assert bot.enviados


async def test_muestra_las_palabras_de_mayor_a_menor(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    a = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    b = await servicio.rules.add_rule(CHAT, "chupito", "🥴")
    servicio.counters.record(CHAT, [b.id])
    servicio.counters.record(CHAT, [b.id])
    servicio.counters.record(CHAT, [a.id])
    await cmd_marcador(hacer_update("/marcador"), cast(Any, contexto))
    texto = bot.enviados[-1][1]
    assert texto.index("chupito") < texto.index("cerveza")


async def test_vuelca_lo_pendiente_antes_de_contar(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Sin el flush previo el marcador enseñaría datos de hace diez segundos y la gente
    pensaría que el bot no cuenta bien."""
    servicio, bot = servicios
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    servicio.counters.record(CHAT, [regla.id])
    await cmd_marcador(hacer_update("/marcador"), cast(Any, contexto))
    assert servicio.counters.pending == 0
    assert "1" in bot.enviados[-1][1]


async def test_sin_ranking_no_muestra_personas(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    await cmd_marcador(hacer_update("/marcador"), cast(Any, contexto))
    assert "Quién más" not in bot.enviados[-1][1]


async def test_con_ranking_muestra_personas(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    await cmd_marcador(hacer_update("/marcador"), cast(Any, contexto))
    assert "Quién" in bot.enviados[-1][1] or "7" in bot.enviados[-1][1]


async def test_una_palabra_con_acento_grave_en_marcador_llega_escapada(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Regresión de la re-revisión: `/marcador` envuelve la palabra entre acentos graves, lo
    que protege de `_` y `*` pero no de un acento grave suelto dentro de la propia palabra
    -- justo el caso que sobrevive a `validar_frase` (revisión final §2, ronda 2).
    """
    servicio, bot = servicios
    regla = await servicio.rules.add_rule(CHAT, "cerveza`", "🍾")
    servicio.counters.record(CHAT, [regla.id])
    await cmd_marcador(hacer_update("/marcador"), cast(Any, contexto))
    texto = bot.enviados[-1][1]
    assert "cerveza\\`" in texto
    assert bot.parse_modes[-1] == "Markdown"


async def test_un_nombre_de_pantalla_con_guion_bajo_llega_escapado(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Regresión de la revisión final, hallazgo §2: un nombre de pantalla con `_` rompía
    /marcador para todo el grupo con parse_mode="Markdown", sin necesitar permiso de nada.
    """
    servicio, bot = servicios
    regla = await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    bot.nombre_miembro = "Pepe_"
    servicio.counters.record(CHAT, [regla.id], user_id=7)
    await cmd_marcador(hacer_update("/marcador"), cast(Any, contexto))
    texto = bot.enviados[-1][1]
    assert "Pepe\\_" in texto
    assert bot.parse_modes[-1] == "Markdown"
