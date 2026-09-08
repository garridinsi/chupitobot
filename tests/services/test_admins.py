from dataclasses import dataclass

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram.error import TelegramError

from chupitobot.db.models import GroupAdmin
from chupitobot.services.admins import AdminService, GroupView
from chupitobot.services.rules import RuleService

CHAT = -1001234567890


@dataclass
class MiembroFalso:
    status: str


class BotFalso:
    def __init__(self, status: str = "administrator") -> None:
        self.status = status
        self.llamadas = 0
        self.excepcion: Exception | None = None

    async def get_chat_member(self, chat_id: int, user_id: int) -> MiembroFalso:
        self.llamadas += 1
        if self.excepcion is not None:
            raise self.excepcion
        return MiembroFalso(status=self.status)


class RelojFalso:
    def __init__(self) -> None:
        self.ahora = 1000.0

    def __call__(self) -> float:
        return self.ahora

    def avanza(self, s: float) -> None:
        self.ahora += s


@pytest.fixture
async def reglas(session_factory: async_sessionmaker[AsyncSession]) -> RuleService:
    service = RuleService(session_factory)
    await service.ensure_group(CHAT, "Los del chupito")
    return service


async def test_administrator_y_creator_son_admin(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    for status in ("administrator", "creator"):
        bot = BotFalso(status)
        servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
        assert await servicio.is_admin(CHAT, 7) is True


async def test_member_no_es_admin(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    servicio = AdminService(session_factory, BotFalso("member"))  # type: ignore[arg-type]
    assert await servicio.is_admin(CHAT, 7) is False


async def test_perder_la_condicion_de_admin_borra_el_vinculo(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    bot = BotFalso("administrator")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    await servicio.link(CHAT, 7)
    bot.status = "member"
    assert await servicio.is_admin(CHAT, 7) is False
    async with session_factory() as session:
        assert (await session.scalars(select(GroupAdmin))).all() == []


async def test_fresh_true_ignora_la_cache(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    bot = BotFalso("administrator")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    await servicio.is_admin(CHAT, 7, fresh=False)
    await servicio.is_admin(CHAT, 7, fresh=True)
    await servicio.is_admin(CHAT, 7, fresh=True)
    assert bot.llamadas == 3


async def test_fresh_false_reutiliza_la_cache_hasta_que_expira(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    bot = BotFalso("administrator")
    reloj = RelojFalso()
    servicio = AdminService(session_factory, bot, cache_ttl_s=60, clock=reloj)  # type: ignore[arg-type]
    await servicio.is_admin(CHAT, 7, fresh=False)
    await servicio.is_admin(CHAT, 7, fresh=False)
    assert bot.llamadas == 1
    reloj.avanza(61)
    await servicio.is_admin(CHAT, 7, fresh=False)
    assert bot.llamadas == 2


async def test_si_telegram_falla_no_se_concede_el_permiso(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    bot = BotFalso("administrator")
    bot.excepcion = TelegramError("chat not found")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    assert await servicio.is_admin(CHAT, 7) is False


async def test_groups_for_solo_devuelve_los_grupos_donde_sigue_siendo_admin(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    bot = BotFalso("administrator")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    await servicio.link(CHAT, 7)
    assert [g.chat_id for g in await servicio.groups_for(7)] == [CHAT]
    bot.status = "member"
    servicio.invalidate_user(7)
    assert await servicio.groups_for(7) == []


OTRO_CHAT = -1009876543210


async def test_groups_visible_para_una_persona_normal_solo_ve_lo_suyo(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    await reglas.ensure_group(OTRO_CHAT, "Otro grupo")
    bot = BotFalso("administrator")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    await servicio.link(CHAT, 7)
    vistas = await servicio.groups_visible_para(7, super_admin=False)
    assert [(v.group.chat_id, v.es_admin) for v in vistas] == [(CHAT, True)]


async def test_groups_visible_para_un_superadmin_ve_todos_marcando_los_ajenos(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    await reglas.ensure_group(OTRO_CHAT, "Otro grupo")
    bot = BotFalso("administrator")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    await servicio.link(CHAT, 7)
    vistas = {
        v.group.chat_id: v.es_admin
        for v in await servicio.groups_visible_para(7, super_admin=True)
    }
    assert vistas == {CHAT: True, OTRO_CHAT: False}


async def test_groups_visible_para_un_superadmin_no_incluye_grupos_que_el_bot_dejo(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    await reglas.ensure_group(OTRO_CHAT, "Otro grupo")
    await reglas.mark_removed(OTRO_CHAT)
    bot = BotFalso("administrator")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    vistas = await servicio.groups_visible_para(7, super_admin=True)
    assert OTRO_CHAT not in {v.group.chat_id for v in vistas}


def test_groupview_es_una_pareja_grupo_es_admin() -> None:
    from chupitobot.db.models import Group

    grupo = Group(chat_id=CHAT, title="x")
    vista = GroupView(group=grupo, es_admin=False)
    assert vista.group is grupo
    assert vista.es_admin is False


# ---- is_member / groups_member_of --------------------------------------------------


@pytest.mark.parametrize("status", ["creator", "administrator", "member"])
async def test_is_member_cierto_para_creator_administrator_y_member(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService, status: str
) -> None:
    servicio = AdminService(session_factory, BotFalso(status))  # type: ignore[arg-type]
    assert await servicio.is_member(CHAT, 7) is True


@pytest.mark.parametrize("status", ["left", "kicked"])
async def test_is_member_falso_para_left_y_kicked(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService, status: str
) -> None:
    servicio = AdminService(session_factory, BotFalso(status))  # type: ignore[arg-type]
    assert await servicio.is_member(CHAT, 7) is False


@dataclass
class MiembroRestringidoFalso:
    status: str
    is_member: bool


class BotRestringidoFalso:
    def __init__(self, es_miembro: bool) -> None:
        self._es_miembro = es_miembro

    async def get_chat_member(self, chat_id: int, user_id: int) -> MiembroRestringidoFalso:
        return MiembroRestringidoFalso(status="restricted", is_member=self._es_miembro)


async def test_is_member_restricted_depende_de_is_member(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    servicio = AdminService(session_factory, BotRestringidoFalso(True))  # type: ignore[arg-type]
    assert await servicio.is_member(CHAT, 7) is True
    servicio2 = AdminService(session_factory, BotRestringidoFalso(False))  # type: ignore[arg-type]
    assert await servicio2.is_member(CHAT, 7) is False


async def test_is_member_falla_en_cerrado_si_telegram_falla(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    bot = BotFalso("member")
    bot.excepcion = TelegramError("chat not found")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    assert await servicio.is_member(CHAT, 7) is False


async def test_is_member_reutiliza_la_misma_cache_que_is_admin(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    """Una sola consulta a Telegram debe bastar para responder is_admin e is_member: no debe
    existir una segunda caché ni una segunda llamada para lo mismo."""
    bot = BotFalso("administrator")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    assert await servicio.is_member(CHAT, 7, fresh=False) is True
    assert await servicio.is_admin(CHAT, 7, fresh=False) is True
    assert bot.llamadas == 1


async def test_groups_member_of_solo_los_grupos_donde_es_miembro_ahora(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    await reglas.ensure_group(OTRO_CHAT, "Otro grupo")
    bot = BotFalso("member")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    assert {g.chat_id for g in await servicio.groups_member_of(7)} == {CHAT, OTRO_CHAT}


async def test_groups_member_of_no_incluye_un_grupo_que_dejo(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    await reglas.ensure_group(OTRO_CHAT, "Otro grupo")
    bot = BotFalso("left")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    assert await servicio.groups_member_of(7) == []


async def test_groups_member_of_no_incluye_grupos_que_el_bot_dejo(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    await reglas.ensure_group(OTRO_CHAT, "Otro grupo")
    await reglas.mark_removed(OTRO_CHAT)
    bot = BotFalso("member")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    assert {g.chat_id for g in await servicio.groups_member_of(7)} == {CHAT}


async def test_groups_member_of_si_getchatmember_falla_no_se_lista(
    session_factory: async_sessionmaker[AsyncSession], reglas: RuleService
) -> None:
    bot = BotFalso("member")
    bot.excepcion = TelegramError("chat not found")
    servicio = AdminService(session_factory, bot)  # type: ignore[arg-type]
    assert await servicio.groups_member_of(7) == []
