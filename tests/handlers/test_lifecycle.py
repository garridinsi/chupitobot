from datetime import UTC, datetime
from typing import Any, cast

from telegram import Chat, ChatMemberAdministrator, ChatMemberLeft, ChatMemberUpdated, Update, User

from chupitobot.container import Services
from chupitobot.db.models import Group, GroupAdmin
from chupitobot.handlers.lifecycle import cmd_config, on_my_chat_member

from .conftest import CHAT, BotFalso, ContextoFalso, hacer_update

YO = User(id=999, first_name="ChupitoBot", is_bot=True)
ADMIN = User(id=7, first_name="Quien Sea", is_bot=False)


def _cambio_de_estado(nuevo: Any, chat_id: int = CHAT) -> Update:
    return Update(
        update_id=1,
        my_chat_member=ChatMemberUpdated(
            chat=Chat(id=chat_id, type=Chat.SUPERGROUP, title="Los del chupito"),
            from_user=ADMIN,
            date=datetime.now(UTC),
            old_chat_member=ChatMemberLeft(user=YO),
            new_chat_member=nuevo,
        ),
    )


async def test_al_anadir_el_bot_se_registra_el_grupo_y_se_vincula_a_quien_lo_anadio(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.rules.delete_group(CHAT)
    await on_my_chat_member(
        _cambio_de_estado(ChatMemberAdministrator(
            user=YO, can_be_edited=False, is_anonymous=False, can_manage_chat=True,
            can_delete_messages=False, can_manage_video_chats=False, can_restrict_members=False,
            can_promote_members=False, can_change_info=False, can_invite_users=False,
            can_post_stories=False, can_edit_stories=False, can_delete_stories=False,
        )),
        cast(Any, contexto),
    )
    async with servicio.counters.session_factory() as session:
        assert await session.get(Group, CHAT) is not None
        assert await session.get(GroupAdmin, (CHAT, 7)) is not None


async def test_al_echar_al_bot_se_marca_la_fecha_de_salida_y_se_vacia_la_cache(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, _ = servicios
    await servicio.rules.add_rule(CHAT, "cerveza", "🍾")
    assert servicio.rules.get(CHAT) is not None
    await on_my_chat_member(_cambio_de_estado(ChatMemberLeft(user=YO)), cast(Any, contexto))
    assert servicio.rules.get(CHAT) is None
    async with servicio.counters.session_factory() as session:
        grupo = await session.get(Group, CHAT)
        assert grupo is not None and grupo.removed_at is not None


async def test_config_vincula_al_admin_y_le_manda_el_enlace(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    servicio, bot = servicios
    bot.status_miembro = "administrator"
    update = hacer_update("/config")
    await cmd_config(update, cast(Any, contexto))
    async with servicio.counters.session_factory() as session:
        assert await session.get(GroupAdmin, (CHAT, 7)) is not None
    assert bot.enviados


async def test_config_rechaza_a_quien_no_es_admin(
    servicios: tuple[Services, BotFalso], contexto: ContextoFalso
) -> None:
    """Quien no es admin toca /config y no pasa nada: ni se le vincula ni se le contesta.

    Antes el bot respondía en el propio grupo "Solo la administración puede usar /config",
    lo que era ruido constante porque /config no está en el menú de los no admins pero sí
    se menciona en /help, y Telegram vuelve pulsable cualquier /comando de un mensaje.
    """
    servicio, bot = servicios
    bot.status_miembro = "member"
    await cmd_config(hacer_update("/config"), cast(Any, contexto))
    async with servicio.counters.session_factory() as session:
        assert await session.get(GroupAdmin, (CHAT, 7)) is None
    assert not bot.enviados
