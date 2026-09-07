"""El teclado de emoji.

Los 73 emoji permitidos caben en un único teclado: Telegram admite 100 botones y 8 por fila.
No hace falta paginar. En el callback_data va el ÍNDICE, no el carácter: los emoji compuestos
ocupan hasta 13 bytes en UTF-8 y el tope del callback_data son 64.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import InlineKeyboardMarkupLimit
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from chupitobot.emoji import ALLOWED_EMOJI
from chupitobot.i18n import t

logger = logging.getLogger(__name__)

CB_CANCELAR = "cancel"
_POR_FILA = int(InlineKeyboardMarkupLimit.BUTTONS_PER_ROW)


def construir_teclado_emoji(
    permitidos: Sequence[str], prefijo: str, idioma: str
) -> InlineKeyboardMarkup:
    filas: list[list[InlineKeyboardButton]] = []
    for comienzo in range(0, len(permitidos), _POR_FILA):
        trozo = permitidos[comienzo : comienzo + _POR_FILA]
        filas.append([
            InlineKeyboardButton(
                emoji, callback_data=f"{prefijo}{ALLOWED_EMOJI.index(emoji)}"
            )
            for emoji in trozo
        ])
    filas.append([
        InlineKeyboardButton(t("panel.boton_cancelar", idioma), callback_data=CB_CANCELAR)
    ])
    return InlineKeyboardMarkup(filas)


async def emojis_permitidos_en(
    context: ContextTypes.DEFAULT_TYPE, chat_id: int
) -> list[str]:
    """Un grupo puede restringir sus reacciones. Mejor no ofrecer lo que va a fallar.

    `available_reactions is None` significa «todas las estándar». Una lista vacía significa
    que el grupo tiene las reacciones apagadas.
    """
    try:
        chat = await context.bot.get_chat(chat_id)
    except TelegramError as error:
        logger.info("No se pudo leer el chat %s: %s", chat_id, type(error).__name__)
        return list(ALLOWED_EMOJI)

    disponibles = getattr(chat, "available_reactions", None)
    if disponibles is None:
        return list(ALLOWED_EMOJI)
    permitidos = {
        str(reaccion.emoji) for reaccion in disponibles if getattr(reaccion, "emoji", None)
    }
    return [emoji for emoji in ALLOWED_EMOJI if emoji in permitidos]
