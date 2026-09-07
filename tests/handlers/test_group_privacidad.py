import logging
from typing import Any, cast

import pytest

from chupitobot.container import Services
from chupitobot.handlers.group import on_group_message
from chupitobot.logging_safety import NoChatContentFilter

from .conftest import CHAT, BotFalso, ContextoFalso, hacer_update

SECRETO = "SECRETO123"


async def test_el_texto_del_mensaje_no_llega_a_ningun_log(
    servicios: tuple[Services, BotFalso],
    contexto: ContextoFalso,
    caplog: pytest.LogCaptureFixture,
) -> None:
    servicio, _ = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")

    filtro = NoChatContentFilter()
    caplog.handler.addFilter(filtro)
    with caplog.at_level(logging.DEBUG):
        await on_group_message(
            hacer_update(f"{SECRETO} quiero una cerveza"), cast(Any, contexto)
        )

    assert SECRETO not in caplog.text
    for registro in caplog.records:
        assert SECRETO not in str(registro.msg)
        assert SECRETO not in repr(registro.args)


async def test_tampoco_llega_cuando_el_handler_revienta(
    servicios: tuple[Services, BotFalso],
    contexto: ContextoFalso,
    caplog: pytest.LogCaptureFixture,
) -> None:
    servicio, bot = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    bot.error_al_reaccionar = RuntimeError("algo se rompió")

    filtro = NoChatContentFilter()
    caplog.handler.addFilter(filtro)
    with caplog.at_level(logging.DEBUG), pytest.raises(RuntimeError):
        await on_group_message(
            hacer_update(f"{SECRETO} quiero una cerveza"), cast(Any, contexto)
        )

    assert SECRETO not in caplog.text


async def test_el_texto_no_acaba_en_la_base_de_datos(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Recorre TODAS las columnas de texto de TODAS las tablas buscando el secreto.

    Si alguien añade en el futuro una tabla que guarde contenido, este test lo caza sin
    tener que acordarse de actualizarlo."""
    from sqlalchemy import select

    from chupitobot.db.models import Base

    servicio, _ = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    await servicio.rules.set_ranking(CHAT, True)
    await on_group_message(hacer_update(f"{SECRETO} quiero una cerveza"), cast(Any, contexto))
    await servicio.counters.flush()

    async with servicio.counters.session_factory() as session:
        for tabla in Base.metadata.sorted_tables:
            filas = (await session.execute(select(tabla))).all()
            assert SECRETO not in repr(filas), f"el secreto apareció en la tabla {tabla.name}"
