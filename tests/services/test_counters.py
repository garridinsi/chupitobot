import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chupitobot.db.models import Rule, UserHit
from chupitobot.services.counters import CounterService
from chupitobot.services.rules import RuleService

CHAT = -1001234567890


@pytest.fixture
async def reglas(session_factory: async_sessionmaker[AsyncSession]) -> RuleService:
    service = RuleService(session_factory)
    await service.ensure_group(CHAT, "Los del chupito")
    return service


async def test_record_no_toca_la_base_de_datos_hasta_el_flush(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    regla = await reglas.add_rule(CHAT, "cerveza", "🍾")
    contadores = CounterService(session_factory)
    contadores.record(CHAT, [regla.id])
    async with session_factory() as session:
        fila = await session.get(Rule, regla.id)
        assert fila is not None and fila.hit_count == 0
    assert contadores.pending == 1


async def test_flush_suma_los_acumulados(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    regla = await reglas.add_rule(CHAT, "cerveza", "🍾")
    contadores = CounterService(session_factory)
    for _ in range(5):
        contadores.record(CHAT, [regla.id])
    await contadores.flush()
    async with session_factory() as session:
        fila = await session.get(Rule, regla.id)
        assert fila is not None and fila.hit_count == 5


async def test_un_segundo_flush_no_vuelve_a_sumar(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    regla = await reglas.add_rule(CHAT, "cerveza", "🍾")
    contadores = CounterService(session_factory)
    contadores.record(CHAT, [regla.id])
    await contadores.flush()
    await contadores.flush()
    async with session_factory() as session:
        fila = await session.get(Rule, regla.id)
        assert fila is not None and fila.hit_count == 1
    assert contadores.pending == 0


async def test_cuenta_todas_las_reglas_que_casaron_no_solo_la_que_reacciono(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    a = await reglas.add_rule(CHAT, "cerveza", "🍾")
    b = await reglas.add_rule(CHAT, "chupito", "🥴")
    contadores = CounterService(session_factory)
    contadores.record(CHAT, [a.id, b.id])
    await contadores.flush()
    async with session_factory() as session:
        assert (await session.get(Rule, a.id)).hit_count == 1  # type: ignore[union-attr]
        assert (await session.get(Rule, b.id)).hit_count == 1  # type: ignore[union-attr]


async def test_sin_user_id_no_se_escribe_nada_por_persona(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    regla = await reglas.add_rule(CHAT, "cerveza", "🍾")
    contadores = CounterService(session_factory)
    contadores.record(CHAT, [regla.id], user_id=None)
    await contadores.flush()
    async with session_factory() as session:
        from sqlalchemy import select

        assert (await session.scalars(select(UserHit))).all() == []


async def test_con_user_id_acumula_por_persona(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    regla = await reglas.add_rule(CHAT, "cerveza", "🍾")
    contadores = CounterService(session_factory)
    contadores.record(CHAT, [regla.id], user_id=7)
    contadores.record(CHAT, [regla.id], user_id=7)
    contadores.record(CHAT, [regla.id], user_id=9)
    await contadores.flush()
    async with session_factory() as session:
        assert (await session.get(UserHit, (CHAT, 7, regla.id))).count == 2  # type: ignore[union-attr]
        assert (await session.get(UserHit, (CHAT, 9, regla.id))).count == 1  # type: ignore[union-attr]


async def test_top_rules_ordena_de_mayor_a_menor(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    a = await reglas.add_rule(CHAT, "cerveza", "🍾")
    b = await reglas.add_rule(CHAT, "chupito", "🥴")
    contadores = CounterService(session_factory)
    contadores.record(CHAT, [b.id])
    contadores.record(CHAT, [b.id])
    contadores.record(CHAT, [a.id])
    await contadores.flush()
    assert await contadores.top_rules(CHAT) == [("chupito", "🥴", 2), ("cerveza", "🍾", 1)]


async def test_flush_de_una_regla_ya_borrada_no_revienta(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    regla = await reglas.add_rule(CHAT, "cerveza", "🍾")
    contadores = CounterService(session_factory)
    contadores.record(CHAT, [regla.id], user_id=7)
    await reglas.delete_rule(regla.id)
    await contadores.flush()
    assert contadores.pending == 0


async def test_si_el_volcado_falla_la_cuenta_vuelve_al_acumulador(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    regla = await reglas.add_rule(CHAT, "cerveza", "🍾")
    contadores = CounterService(session_factory)
    contadores.record(CHAT, [regla.id])

    def fabrica_rota() -> AsyncSession:
        raise RuntimeError("la base de datos no responde")

    buena = contadores.session_factory
    contadores.session_factory = fabrica_rota  # type: ignore[assignment]
    with pytest.raises(RuntimeError):
        await contadores.flush()
    contadores.session_factory = buena

    assert contadores.pending == 1

    await contadores.flush()
    async with session_factory() as session:
        fila = await session.get(Rule, regla.id)
        assert fila is not None and fila.hit_count == 1


async def test_descartar_de_grupo_solo_tira_lo_de_ese_grupo_y_no_toca_por_regla(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    """Unitario y aislado del handler: `descartar_de_grupo` solo debe vaciar las entradas
    de `_por_persona` de ese chat. `_por_regla` (y por tanto `top_rules`) no es dato
    personal y no debe verse afectado, ni tampoco los datos por persona de otro grupo.
    """
    otro_chat = CHAT - 1
    await reglas.ensure_group(otro_chat, "Otro grupo")
    a = await reglas.add_rule(CHAT, "cerveza", "🍾")
    b = await reglas.add_rule(otro_chat, "chupito", "🥴")

    contadores = CounterService(session_factory)
    contadores.record(CHAT, [a.id], user_id=7)
    contadores.record(otro_chat, [b.id], user_id=9)
    pendientes_antes = contadores.pending

    contadores.descartar_de_grupo(CHAT)

    assert contadores.pending == pendientes_antes - 1
    await contadores.flush()
    assert await contadores.top_users(CHAT) == []
    assert await contadores.top_users(otro_chat) == [(9, 1)]
    # `_por_regla` no lo toca `descartar_de_grupo`: el contador agregado de la regla de CHAT
    # sigue vivo y se vuelca igual.
    top_reglas_chat = await contadores.top_rules(CHAT)
    assert [(palabra, cuenta) for palabra, _, cuenta in top_reglas_chat] == [("cerveza", 1)]


async def test_descartar_de_persona_solo_tira_lo_de_esa_persona_en_ese_grupo(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    """Igual que el anterior, pero acotado a una persona: otras personas del mismo grupo y
    el contador agregado por regla deben sobrevivir intactos.
    """
    regla = await reglas.add_rule(CHAT, "cerveza", "🍾")
    contadores = CounterService(session_factory)
    contadores.record(CHAT, [regla.id], user_id=7)
    contadores.record(CHAT, [regla.id], user_id=9)
    pendientes_antes = contadores.pending

    contadores.descartar_de_persona(CHAT, 7)

    assert contadores.pending == pendientes_antes - 1
    await contadores.flush()
    assert await contadores.top_users(CHAT) == [(9, 1)]
    async with session_factory() as session:
        fila = await session.get(Rule, regla.id)
        assert fila is not None and fila.hit_count == 2
