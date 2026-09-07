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

    OJO, esto es contraintuitivo y está medido contra la API real, no adivinado: la API cruda
    de Telegram OMITE el campo `available_reactions` cuando el grupo permite todas las
    reacciones estándar (verificado con `curl` contra un grupo real: la clave no aparece en el
    JSON). Pero python-telegram-bot convierte ese campo ausente en una **tupla vacía**, no en
    `None`. Con PTB no hay forma de distinguir "el campo no vino" de "vino como lista vacía":
    las dos llegan como `()`.

    Por eso una secuencia vacía se trata aquí como "todas las estándar permitidas", NO como
    "ninguna permitida". La versión anterior de esta función hacía lo contrario y era un bug de
    producción: casi ningún grupo restringe sus reacciones a mano, así que el caso normal caía
    en "ninguna permitida" y el panel no dejaba dar de alta ni una sola palabra en el caso
    corriente. Si de verdad hay que fallar hacia un lado, que sea ofreciendo emoji que quizá no
    funcionen, no bloqueando la configuración entera.

    Si un grupo SÍ tiene las reacciones realmente desactivadas, el intento de reaccionar falla
    en el grupo, y `_reaccion_rechazada` (`handlers/group.py`) ya desactiva esa regla en
    concreto y avisa al admin con el motivo — ese caso raro está cubierto por otro camino, no
    por este. El mensaje de "reacciones restringidas" del panel se reserva para cuando la lista
    SÍ trae contenido pero, tras filtrar por los 73 emoji válidos como reacción de bot, no queda
    ninguno utilizable: eso sí es una restricción real e incompatible.
    """
    try:
        chat = await context.bot.get_chat(chat_id)
    except TelegramError as error:
        logger.info("No se pudo leer el chat %s: %s", chat_id, type(error).__name__)
        return list(ALLOWED_EMOJI)

    disponibles = getattr(chat, "available_reactions", None)
    if not disponibles:
        return list(ALLOWED_EMOJI)
    permitidos = {
        str(reaccion.emoji) for reaccion in disponibles if getattr(reaccion, "emoji", None)
    }
    return [emoji for emoji in ALLOWED_EMOJI if emoji in permitidos]
