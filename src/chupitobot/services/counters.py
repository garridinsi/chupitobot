"""Contadores agregados.

`record` es síncrono y solo toca memoria: la ruta caliente no espera a la base de datos para
contar. `flush` lo vuelca en lote. Si el proceso muere entre dos volcados se pierden unos
segundos de cuenta; para un contador de chupitos eso es irrelevante, y a cambio la
granularidad temporal que llega al disco es nula.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Sequence

from sqlalchemy import desc, func, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chupitobot.db.models import Rule, UserHit

logger = logging.getLogger(__name__)


class CounterService:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory
        self._por_regla: Counter[int] = Counter()
        self._por_persona: Counter[tuple[int, int, int]] = Counter()

    @property
    def pending(self) -> int:
        return len(self._por_regla) + len(self._por_persona)

    def record(
        self, chat_id: int, rule_ids: Sequence[int], user_id: int | None = None
    ) -> None:
        """Anota una aparición de cada regla. `user_id` solo si el grupo tiene ranking."""
        for rule_id in rule_ids:
            self._por_regla[rule_id] += 1
            if user_id is not None:
                self._por_persona[(chat_id, user_id, rule_id)] += 1

    def descartar_de_grupo(self, chat_id: int) -> None:
        """Tira, sin volcar, lo pendiente en memoria de todas las personas de este grupo.

        Debe llamarse ANTES de un borrado en la base de datos (p. ej. apagar el ranking).
        Sin esto, un `record()` de los últimos segundos sobrevive en `_por_persona` y el
        siguiente `flush` (hasta `COUNTER_FLUSH_INTERVAL_S` después) reinserta filas de
        `user_hits` que el borrado acababa de eliminar.
        """
        for clave in [k for k in self._por_persona if k[0] == chat_id]:
            del self._por_persona[clave]

    def descartar_de_persona(self, chat_id: int, user_id: int) -> None:
        """Igual que `descartar_de_grupo`, pero solo para una persona (p. ej. /olvidame).

        Debe llamarse ANTES del `delete` en la base de datos, por el mismo motivo: si no,
        decir la palabra justo antes de pedir /olvidame deja la fila viva en memoria y el
        siguiente volcado la resucita.
        """
        for clave in [
            k for k in self._por_persona if k[0] == chat_id and k[1] == user_id
        ]:
            del self._por_persona[clave]

    async def flush(self) -> None:
        if not self._por_regla and not self._por_persona:
            return
        por_regla, self._por_regla = self._por_regla, Counter()
        por_persona, self._por_persona = self._por_persona, Counter()

        try:
            await self._volcar(por_regla, por_persona)
        except Exception as error:
            # La transacción hizo rollback, así que nada llegó a aplicarse. Devolvemos lo
            # extraído al acumulador para que el siguiente volcado lo reintente. Sin esto,
            # un fallo de la base de datos se come la cuenta en silencio y para siempre.
            # Esto asume que `_volcar` es atómica (todo o nada); si dejara de serlo, devolver
            # al acumulador podría duplicar lo que sí llegó a aplicarse.
            self._por_regla.update(por_regla)
            self._por_persona.update(por_persona)
            logger.error(
                "Falló el volcado de contadores (%s); %s reglas devueltas al acumulador",
                type(error).__name__,
                len(por_regla),
            )
            raise

    async def _volcar(
        self, por_regla: Counter[int], por_persona: Counter[tuple[int, int, int]]
    ) -> None:
        async with self.session_factory() as session:
            for rule_id, cuantas in por_regla.items():
                await session.execute(
                    update(Rule)
                    .where(Rule.id == rule_id)
                    .values(hit_count=Rule.hit_count + cuantas)
                )
            for (chat_id, user_id, rule_id), cuantas in por_persona.items():
                # Si la regla se borró entre el record y el flush, la clave foránea rechaza
                # la fila; se descarta en silencio porque el dato ya no tiene dueño.
                existe = await session.scalar(select(Rule.id).where(Rule.id == rule_id))
                if existe is None:
                    continue
                sentencia = sqlite_insert(UserHit).values(
                    chat_id=chat_id, user_id=user_id, rule_id=rule_id, count=cuantas
                )
                await session.execute(
                    sentencia.on_conflict_do_update(
                        index_elements=[UserHit.chat_id, UserHit.user_id, UserHit.rule_id],
                        set_={"count": UserHit.count + cuantas},
                    )
                )
            await session.commit()

    async def top_rules(self, chat_id: int, limit: int = 20) -> list[tuple[str, str, int]]:
        async with self.session_factory() as session:
            filas = await session.execute(
                select(Rule.phrase, Rule.emoji, Rule.hit_count)
                .where(Rule.chat_id == chat_id)
                .order_by(desc(Rule.hit_count), Rule.position)
                .limit(limit)
            )
            return [(p, e, c) for p, e, c in filas.all()]

    async def top_users(self, chat_id: int, limit: int = 10) -> list[tuple[int, int]]:
        async with self.session_factory() as session:
            filas = await session.execute(
                select(UserHit.user_id, func.sum(UserHit.count).label("total"))
                .where(UserHit.chat_id == chat_id)
                .group_by(UserHit.user_id)
                .order_by(desc("total"))
                .limit(limit)
            )
            return [(int(u), int(t)) for u, t in filas.all()]
