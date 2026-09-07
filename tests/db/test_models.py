from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chupitobot.db.models import Group, GroupAdmin, Rule, UserHit


async def _grupo_con_regla(factory: async_sessionmaker[AsyncSession]) -> tuple[int, int]:
    async with factory() as session:
        grupo = Group(chat_id=-1001234567890, title="Los del chupito")
        regla = Rule(
            chat_id=grupo.chat_id, phrase="cerveza", phrase_norm="cerveza",
            emoji="🍾", position=0,
        )
        session.add_all([grupo, regla])
        await session.flush()
        session.add(GroupAdmin(chat_id=grupo.chat_id, user_id=7))
        session.add(UserHit(chat_id=grupo.chat_id, user_id=7, rule_id=regla.id, count=3))
        await session.commit()
        return grupo.chat_id, regla.id


async def test_valores_por_defecto(session_factory: async_sessionmaker[AsyncSession]) -> None:
    chat_id, rule_id = await _grupo_con_regla(session_factory)
    async with session_factory() as session:
        grupo = await session.get(Group, chat_id)
        regla = await session.get(Rule, rule_id)
        assert grupo is not None and regla is not None
        assert grupo.ranking_enabled is False
        assert grupo.default_cooldown_s == 0
        assert grupo.removed_at is None
        assert regla.enabled is True
        assert regla.hit_count == 0
        assert regla.cooldown_s is None


async def test_borrar_el_grupo_arrastra_reglas_admins_y_contadores(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    chat_id, _ = await _grupo_con_regla(session_factory)
    async with session_factory() as session:
        grupo = await session.get(Group, chat_id)
        assert grupo is not None
        await session.delete(grupo)
        await session.commit()
    async with session_factory() as session:
        assert (await session.scalars(select(Rule))).all() == []
        assert (await session.scalars(select(GroupAdmin))).all() == []
        assert (await session.scalars(select(UserHit))).all() == []


async def test_borrar_una_regla_arrastra_sus_contadores_por_persona(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, rule_id = await _grupo_con_regla(session_factory)
    async with session_factory() as session:
        regla = await session.get(Rule, rule_id)
        assert regla is not None
        await session.delete(regla)
        await session.commit()
    async with session_factory() as session:
        assert (await session.scalars(select(UserHit))).all() == []


async def test_no_se_puede_repetir_la_misma_palabra_en_un_grupo(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    import sqlalchemy.exc

    chat_id, _ = await _grupo_con_regla(session_factory)
    async with session_factory() as session:
        session.add(
            Rule(chat_id=chat_id, phrase="CERVEZA", phrase_norm="cerveza", emoji="🥴", position=1)
        )
        try:
            await session.commit()
        except sqlalchemy.exc.IntegrityError:
            return
    raise AssertionError("se permitió duplicar phrase_norm dentro del mismo grupo")


async def test_las_claves_foraneas_estan_activadas_en_sqlite(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # SQLite ignora las claves foráneas salvo que se active el PRAGMA en cada conexión.
    # Sin este test, las cascadas parecerían funcionar por el ORM y fallarían en producción
    # en cuanto un borrado no pasara por él.
    import sqlalchemy.exc

    async with session_factory() as session:
        session.add(Rule(chat_id=-999, phrase="x", phrase_norm="x", emoji="🍾", position=0))
        try:
            await session.commit()
        except sqlalchemy.exc.IntegrityError:
            return
    raise AssertionError("se insertó una regla apuntando a un grupo inexistente")
