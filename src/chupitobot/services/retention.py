"""Purga de los grupos de los que se echó al bot, pasado el periodo de gracia.

El periodo de gracia existe porque una expulsión accidental no debería destruir el marcador
del grupo. A cero, el borrado es inmediato.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chupitobot.db.models import Group

logger = logging.getLogger(__name__)


async def purgar_grupos_abandonados(
    session_factory: async_sessionmaker[AsyncSession],
    retention_days: int,
    ahora: datetime | None = None,
) -> list[int]:
    limite = (ahora or datetime.now(UTC)) - timedelta(days=retention_days)
    async with session_factory() as session:
        grupos = list(
            (
                await session.scalars(
                    select(Group).where(
                        Group.removed_at.is_not(None), Group.removed_at <= limite
                    )
                )
            ).all()
        )
        for grupo in grupos:
            await session.delete(grupo)
        if grupos:
            await session.commit()
    purgados = [g.chat_id for g in grupos]
    if purgados:
        logger.info("Purgados %s grupos abandonados", len(purgados))
    return purgados
