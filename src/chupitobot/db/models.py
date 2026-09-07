"""Las cuatro tablas del sistema.

Ninguna guarda texto de mensajes, identificadores de mensajes ni marcas de tiempo por
evento. El contador es una columna INTEGER precisamente para que no exista una tabla de
eventos de la que se pudiera reconstruir una conversación.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _ahora() -> datetime:
    return datetime.now(UTC)


class Group(Base):
    __tablename__ = "groups"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    title: Mapped[str] = mapped_column(String(256), default="")
    language: Mapped[str] = mapped_column(String(8), default="es")
    ranking_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    default_cooldown_s: Mapped[int] = mapped_column(Integer, default=0)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ahora)

    rules: Mapped[list[Rule]] = relationship(
        back_populates="group", cascade="all, delete-orphan", passive_deletes=True
    )
    admins: Mapped[list[GroupAdmin]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class GroupAdmin(Base):
    __tablename__ = "group_admins"

    chat_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("groups.chat_id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ahora)


class Rule(Base):
    __tablename__ = "rules"
    __table_args__ = (UniqueConstraint("chat_id", "phrase_norm", name="uq_regla_por_grupo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("groups.chat_id", ondelete="CASCADE"), index=True
    )
    phrase: Mapped[str] = mapped_column(String(64))
    phrase_norm: Mapped[str] = mapped_column(String(64))
    emoji: Mapped[str] = mapped_column(String(16))
    position: Mapped[int] = mapped_column(Integer, default=0)
    cooldown_s: Mapped[int | None] = mapped_column(Integer, default=None)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    disabled_reason: Mapped[str | None] = mapped_column(String(64), default=None)
    hit_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ahora)

    group: Mapped[Group] = relationship(back_populates="rules")
    hits: Mapped[list[UserHit]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class UserHit(Base):
    """Solo se escribe si el grupo tiene el ranking activado. Ver Group.ranking_enabled."""

    __tablename__ = "user_hits"

    chat_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("groups.chat_id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    rule_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("rules.id", ondelete="CASCADE"), primary_key=True
    )
    count: Mapped[int] = mapped_column(Integer, default=0)
