from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chupitobot.db.models import Group, Rule
from chupitobot.services.retention import purgar_grupos_abandonados
from chupitobot.services.rules import RuleService

CHAT = -1001234567890


async def _grupo_abandonado_hace(
    factory: async_sessionmaker[AsyncSession], dias: int, chat_id: int = CHAT
) -> None:
    servicio = RuleService(factory)
    await servicio.ensure_group(chat_id, "Los del chupito")
    await servicio.add_rule(chat_id, "cerveza", "🍾")
    async with factory() as session:
        grupo = await session.get(Group, chat_id)
        assert grupo is not None
        grupo.removed_at = datetime.now(UTC) - timedelta(days=dias)
        await session.commit()


async def test_purga_los_grupos_pasado_el_periodo_de_gracia(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _grupo_abandonado_hace(session_factory, dias=31)
    purgados = await purgar_grupos_abandonados(session_factory, retention_days=30)
    assert purgados == [CHAT]
    async with session_factory() as session:
        assert await session.get(Group, CHAT) is None
        assert (await session.scalars(select(Rule))).all() == []


async def test_no_purga_dentro_del_periodo_de_gracia(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _grupo_abandonado_hace(session_factory, dias=29)
    assert await purgar_grupos_abandonados(session_factory, retention_days=30) == []
    async with session_factory() as session:
        assert await session.get(Group, CHAT) is not None


async def test_no_toca_los_grupos_activos(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    servicio = RuleService(session_factory)
    await servicio.ensure_group(CHAT, "Los del chupito")
    assert await purgar_grupos_abandonados(session_factory, retention_days=30) == []


async def test_con_retencion_cero_purga_inmediatamente(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _grupo_abandonado_hace(session_factory, dias=0)
    assert await purgar_grupos_abandonados(session_factory, retention_days=0) == [CHAT]
