"""¿Es esta persona administradora de este grupo AHORA MISMO?

Único módulo de `services/` que habla con la API de Telegram, porque la respuesta solo la
tiene Telegram y guardarla sería justo el error que este módulo existe para evitar.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import Bot
from telegram.error import TelegramError

from chupitobot.db.models import Group, GroupAdmin

logger = logging.getLogger(__name__)

_ESTADOS_DE_ADMIN = frozenset({"administrator", "creator"})


@dataclass(frozen=True, slots=True)
class GroupView:
    """Un grupo tal y como se pinta en el panel: el grupo y si quien lo ve es administradora
    de verdad de él (`es_admin=True`) o solo lo ve por ser superadministradora (`False`).

    Esta distinción es la que decide si el panel dibuja botones de acción. No es, ni debe
    usarse como, una autorización de escritura: eso lo sigue decidiendo únicamente
    `AdminService.is_admin(..., fresh=True)` en el momento de escribir.
    """

    group: Group
    es_admin: bool


class AdminService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        bot: Bot,
        cache_ttl_s: int = 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session_factory = session_factory
        self._bot = bot
        self._ttl = cache_ttl_s
        self._clock = clock
        self._cache: dict[tuple[int, int], tuple[bool, float]] = {}

    def invalidate_user(self, user_id: int) -> None:
        for clave in [c for c in self._cache if c[1] == user_id]:
            del self._cache[clave]

    async def is_admin(self, chat_id: int, user_id: int, *, fresh: bool = True) -> bool:
        clave = (chat_id, user_id)
        if not fresh:
            guardado = self._cache.get(clave)
            if guardado is not None and (self._clock() - guardado[1]) < self._ttl:
                return guardado[0]

        try:
            miembro = await self._bot.get_chat_member(chat_id=chat_id, user_id=user_id)
            es_admin = miembro.status in _ESTADOS_DE_ADMIN
        except TelegramError as error:
            # No conceder el permiso ante la duda. Un portero que falla en abierto no es un
            # portero.
            logger.warning(
                "No se pudo verificar al admin (chat_id=%s): %s", chat_id, type(error).__name__
            )
            es_admin = False

        self._cache[clave] = (es_admin, self._clock())
        if not es_admin:
            await self.unlink(chat_id, user_id)
        return es_admin

    async def link(self, chat_id: int, user_id: int) -> None:
        async with self._session_factory() as session:
            sentencia = sqlite_insert(GroupAdmin).values(chat_id=chat_id, user_id=user_id)
            await session.execute(
                sentencia.on_conflict_do_nothing(
                    index_elements=[GroupAdmin.chat_id, GroupAdmin.user_id]
                )
            )
            await session.commit()

    async def unlink(self, chat_id: int, user_id: int) -> None:
        async with self._session_factory() as session:
            await session.execute(
                delete(GroupAdmin).where(
                    GroupAdmin.chat_id == chat_id, GroupAdmin.user_id == user_id
                )
            )
            await session.commit()

    async def linked_admins(self, chat_id: int) -> list[int]:
        """Admins vinculados de un grupo que siguen siéndolo, para avisarles por privado.

        Filtra por `is_admin(fresh=False)`, igual que `groups_for`: es una notificación, no
        una escritura, así que una caché de hasta un minuto es aceptable. Sin este filtro, a
        alguien a quien se degradó le seguirían llegando el título del grupo y las frases de
        sus reglas.
        """
        async with self._session_factory() as session:
            filas = await session.scalars(
                select(GroupAdmin.user_id).where(GroupAdmin.chat_id == chat_id)
            )
            user_ids = [int(u) for u in filas.all()]
        vigentes = []
        for user_id in user_ids:
            if await self.is_admin(chat_id, user_id, fresh=False):
                vigentes.append(user_id)
        return vigentes

    async def groups_for(self, user_id: int) -> list[Group]:
        """Grupos vinculados en los que la persona sigue siendo admin.

        Usa la caché: para pintar un menú, un dato de hasta un minuto es aceptable. Las
        escrituras vuelven a preguntar con fresh=True.
        """
        async with self._session_factory() as session:
            grupos = list(
                (
                    await session.scalars(
                        select(Group)
                        .join(GroupAdmin, GroupAdmin.chat_id == Group.chat_id)
                        .where(GroupAdmin.user_id == user_id, Group.removed_at.is_(None))
                        .order_by(Group.title)
                    )
                ).all()
            )
        vigentes = []
        for grupo in grupos:
            if await self.is_admin(grupo.chat_id, user_id, fresh=False):
                vigentes.append(grupo)
        return vigentes

    async def groups_visible_para(
        self, user_id: int, *, super_admin: bool
    ) -> list[GroupView]:
        """Grupos que esta persona puede abrir desde el panel.

        Para una persona normal es exactamente `groups_for`: sus grupos, todos con
        `es_admin=True`.

        Para una superadministradora incluye ADEMÁS todos los grupos que el bot conoce y no
        ha dejado (`removed_at is None`), marcados `es_admin=False` salvo los que también
        administra de verdad. No amplía ningún permiso de escritura: solo qué se lista y se
        pinta.
        """
        grupos_admin = await self.groups_for(user_id)
        if not super_admin:
            return [GroupView(group=grupo, es_admin=True) for grupo in grupos_admin]

        chat_ids_admin = {grupo.chat_id for grupo in grupos_admin}
        async with self._session_factory() as session:
            todos = list(
                (
                    await session.scalars(
                        select(Group).where(Group.removed_at.is_(None)).order_by(Group.title)
                    )
                ).all()
            )
        return [
            GroupView(group=grupo, es_admin=grupo.chat_id in chat_ids_admin) for grupo in todos
        ]
