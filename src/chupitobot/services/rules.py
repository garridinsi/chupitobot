"""Única puerta de entrada a la configuración de los grupos.

Posee la caché en memoria que consulta la ruta caliente. Todo lo que escribe en `rules` o en
`groups` pasa por aquí, y por eso puede garantizar que la caché nunca queda obsoleta.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chupitobot.db.models import Group, Rule, UserHit
from chupitobot.emoji import is_allowed
from chupitobot.matching.matcher import CompiledRule, RuleIndex
from chupitobot.matching.normalize import normalize_phrase

MAX_REGLAS_POR_GRUPO = 200
MAX_LONGITUD_PALABRA = 64


class RuleError(Exception):
    """Error de uso que la interfaz debe traducir a un mensaje para el admin."""


class PhraseNotSingleWord(RuleError):
    pass


class DuplicatePhrase(RuleError):
    pass


class EmojiNotAllowed(RuleError):
    pass


class TooManyRules(RuleError):
    pass


def validar_frase(phrase: str) -> str:
    """Valida y devuelve la forma normalizada. Única fuente de verdad de qué es una palabra
    válida: la usa `add_rule` y también el panel para rechazar cuanto antes, en el paso de
    escribir la palabra en vez de esperar al de elegir el emoji.
    """
    normalizada = normalize_phrase(phrase)
    if not normalizada or " " in normalizada or len(normalizada) > MAX_LONGITUD_PALABRA:
        raise PhraseNotSingleWord(phrase)
    return normalizada


@dataclass(frozen=True, slots=True)
class GroupConfig:
    chat_id: int
    language: str
    ranking_enabled: bool
    default_cooldown_s: int
    index: RuleIndex
    title: str


class RuleService:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory
        self._cache: dict[int, GroupConfig] = {}

    # ---- caché -------------------------------------------------------------

    def get(self, chat_id: int) -> GroupConfig | None:
        """Consulta síncrona desde la caché. Es lo que usa la ruta caliente."""
        return self._cache.get(chat_id)

    def forget(self, chat_id: int) -> None:
        self._cache.pop(chat_id, None)

    async def preload(self) -> None:
        async with self.session_factory() as session:
            chat_ids = (await session.scalars(select(Group.chat_id))).all()
        for chat_id in chat_ids:
            await self.refresh(chat_id)

    async def refresh(self, chat_id: int) -> GroupConfig | None:
        async with self.session_factory() as session:
            grupo = await session.get(Group, chat_id)
            if grupo is None:
                self.forget(chat_id)
                return None
            reglas = (
                await session.scalars(
                    select(Rule)
                    .where(Rule.chat_id == chat_id, Rule.enabled.is_(True))
                    .order_by(Rule.position, Rule.id)
                )
            ).all()
            compiladas = [
                CompiledRule(
                    rule_id=r.id,
                    phrase_norm=r.phrase_norm,
                    emoji=r.emoji,
                    position=r.position,
                    cooldown_s=(
                        r.cooldown_s if r.cooldown_s is not None else grupo.default_cooldown_s
                    ),
                )
                for r in reglas
            ]
            config = GroupConfig(
                chat_id=chat_id,
                language=grupo.language,
                ranking_enabled=grupo.ranking_enabled,
                default_cooldown_s=grupo.default_cooldown_s,
                index=RuleIndex(compiladas),
                title=grupo.title,
            )
        self._cache[chat_id] = config
        return config

    # ---- grupos ------------------------------------------------------------

    async def ensure_group(self, chat_id: int, title: str) -> Group:
        async with self.session_factory() as session:
            grupo = await session.get(Group, chat_id)
            if grupo is None:
                grupo = Group(chat_id=chat_id, title=title[:256])
                session.add(grupo)
            else:
                grupo.title = title[:256]
                grupo.removed_at = None
            await session.commit()
        await self.refresh(chat_id)
        return grupo

    async def delete_group(self, chat_id: int) -> None:
        async with self.session_factory() as session:
            grupo = await session.get(Group, chat_id)
            if grupo is not None:
                await session.delete(grupo)
                await session.commit()
        self.forget(chat_id)

    async def set_cooldown(self, chat_id: int, seconds: int) -> None:
        await self._actualiza_grupo(chat_id, default_cooldown_s=max(0, seconds))

    async def set_language(self, chat_id: int, language: str) -> None:
        await self._actualiza_grupo(chat_id, language=language)

    async def set_ranking(self, chat_id: int, enabled: bool) -> None:
        async with self.session_factory() as session:
            if not enabled:
                await session.execute(delete(UserHit).where(UserHit.chat_id == chat_id))
            await session.execute(
                update(Group).where(Group.chat_id == chat_id).values(ranking_enabled=enabled)
            )
            await session.commit()
        await self.refresh(chat_id)

    async def _actualiza_grupo(self, chat_id: int, **valores: object) -> None:
        async with self.session_factory() as session:
            await session.execute(update(Group).where(Group.chat_id == chat_id).values(**valores))
            await session.commit()
        await self.refresh(chat_id)

    # ---- reglas ------------------------------------------------------------

    async def list_rules(self, chat_id: int) -> list[Rule]:
        async with self.session_factory() as session:
            filas = await session.scalars(
                select(Rule).where(Rule.chat_id == chat_id).order_by(Rule.position, Rule.id)
            )
            return list(filas.all())

    async def add_rule(self, chat_id: int, phrase: str, emoji: str) -> Rule:
        normalizada = validar_frase(phrase)
        if not is_allowed(emoji):
            raise EmojiNotAllowed(emoji)

        async with self.session_factory() as session:
            existentes = (
                await session.scalars(select(Rule).where(Rule.chat_id == chat_id))
            ).all()
            if len(existentes) >= MAX_REGLAS_POR_GRUPO:
                raise TooManyRules(chat_id)
            if any(r.phrase_norm == normalizada for r in existentes):
                raise DuplicatePhrase(normalizada)
            regla = Rule(
                chat_id=chat_id,
                phrase=phrase.strip()[:MAX_LONGITUD_PALABRA],
                phrase_norm=normalizada,
                emoji=emoji,
                position=max((r.position for r in existentes), default=-1) + 1,
            )
            session.add(regla)
            await session.commit()
        await self.refresh(chat_id)
        return regla

    async def delete_rule(self, rule_id: int) -> int:
        chat_id = await self.chat_de(rule_id)
        async with self.session_factory() as session:
            regla = await session.get(Rule, rule_id)
            if regla is not None:
                await session.delete(regla)
                await session.commit()
        await self.refresh(chat_id)
        return chat_id

    async def set_emoji(self, rule_id: int, emoji: str) -> int:
        if not is_allowed(emoji):
            raise EmojiNotAllowed(emoji)
        chat_id = await self.chat_de(rule_id)
        async with self.session_factory() as session:
            await session.execute(
                update(Rule)
                .where(Rule.id == rule_id)
                .values(emoji=emoji, enabled=True, disabled_reason=None)
            )
            await session.commit()
        await self.refresh(chat_id)
        return chat_id

    async def disable_rule(self, rule_id: int, reason: str) -> int:
        chat_id = await self.chat_de(rule_id)
        async with self.session_factory() as session:
            await session.execute(
                update(Rule)
                .where(Rule.id == rule_id)
                .values(enabled=False, disabled_reason=reason[:64])
            )
            await session.commit()
        await self.refresh(chat_id)
        return chat_id

    async def move_rule(self, rule_id: int, delta: int) -> int:
        """Intercambia la regla con su vecina. delta=-1 sube, delta=+1 baja."""
        chat_id = await self.chat_de(rule_id)
        reglas = await self.list_rules(chat_id)
        indices = {r.id: i for i, r in enumerate(reglas)}
        actual = indices[rule_id]
        destino = actual + delta
        if not 0 <= destino < len(reglas):
            return chat_id
        async with self.session_factory() as session:
            for posicion, regla in enumerate(reglas):
                nueva = posicion
                if posicion == actual:
                    nueva = destino
                elif posicion == destino:
                    nueva = actual
                await session.execute(
                    update(Rule).where(Rule.id == regla.id).values(position=nueva)
                )
            await session.commit()
        await self.refresh(chat_id)
        return chat_id

    async def reset_counters(self, chat_id: int) -> None:
        async with self.session_factory() as session:
            await session.execute(update(Rule).where(Rule.chat_id == chat_id).values(hit_count=0))
            await session.execute(delete(UserHit).where(UserHit.chat_id == chat_id))
            await session.commit()

    async def mark_removed(self, chat_id: int) -> None:
        """Arranca el periodo de gracia. La purga la hace services/retention.py."""
        from datetime import UTC, datetime

        async with self.session_factory() as session:
            await session.execute(
                update(Group).where(Group.chat_id == chat_id).values(removed_at=datetime.now(UTC))
            )
            await session.commit()
        self.forget(chat_id)

    async def chat_de(self, rule_id: int) -> int:
        async with self.session_factory() as session:
            chat_id = await session.scalar(select(Rule.chat_id).where(Rule.id == rule_id))
        if chat_id is None:
            raise RuleError(f"regla {rule_id} inexistente")
        return int(chat_id)
