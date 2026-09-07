"""Alta y baja del bot en grupos, y cómo un admin llega al panel privado.

El descubrimiento de grupos es por vinculación explícita, no por escaneo: preguntar a
Telegram por los administradores de todos los grupos del sistema cada vez que alguien abre
el panel no escala y además es información que no necesitamos tener guardada.
"""

from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ChatType
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from chupitobot.container import services
from chupitobot.i18n import resolve_language, t

logger = logging.getLogger(__name__)

_DENTRO = frozenset(
    {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER}
)


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cambio = update.my_chat_member
    if cambio is None or cambio.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    svc = services(context)
    chat_id = cambio.chat.id
    estado = cambio.new_chat_member.status

    if estado in _DENTRO:
        await svc.rules.ensure_group(chat_id, cambio.chat.title or str(chat_id))
        quien = cambio.from_user
        if quien is not None and await svc.admins.is_admin(chat_id, quien.id):
            await svc.admins.link(chat_id, quien.id)
        logger.info("Alta en el grupo %s", chat_id)
    else:
        await svc.rules.mark_removed(chat_id)
        logger.info("Baja en el grupo %s; empieza el periodo de gracia", chat_id)


async def cmd_config(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    mensaje = update.effective_message
    chat = update.effective_chat
    quien = update.effective_user
    if mensaje is None or chat is None or quien is None:
        return
    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    svc = services(context)
    idioma = resolve_language(quien.language_code)

    if not await svc.admins.is_admin(chat.id, quien.id):
        # Silencio a propósito, sin excepción. /config no está en el menú `/` de los no
        # admins, pero /help lo menciona y Telegram vuelve pulsable cualquier /comando de
        # un mensaje: por eso lo tocan sin querer, en un grupo con gente real, todo el
        # rato. Contestar aquí —aunque fuera para explicarlo— reproduce exactamente el
        # ruido que se quiere evitar. El precio, ya aceptado: a quien lo degraden de admin
        # no se le da ninguna pista de por qué /config dejó de responderle. No es un olvido.
        return

    await svc.rules.ensure_group(chat.id, chat.title or str(chat.id))
    await svc.admins.link(chat.id, quien.id)

    usuario_bot = await context.bot.get_me()
    enlace = f"https://t.me/{usuario_bot.username}?start=g{chat.id}"
    teclado = InlineKeyboardMarkup(
        [[InlineKeyboardButton(
            t("grupo.config_boton", idioma, titulo=chat.title or ""), url=enlace
        )]]
    )
    try:
        # send_message y no reply_text: el handler no necesita responder en hilo y así no
        # depende de que el Message venga enlazado a un Bot, que es lo que complica los tests.
        await context.bot.send_message(
            chat_id=chat.id, text=t("grupo.config_enlace", idioma), reply_markup=teclado
        )
    except TelegramError as error:
        logger.warning("No se pudo responder a /config en %s: %s", chat.id, type(error).__name__)
