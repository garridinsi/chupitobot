"""El marcador, bajo demanda.

No hay mensaje fijado que se auto-edite: con 20 mensajes por minuto de tope en un grupo, un
marcador que se re-edita en cada acierto es un generador de errores 429. Ver spec §7.4.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import ContextTypes
from telegram.helpers import escape_markdown

from chupitobot.container import services
from chupitobot.i18n import t

logger = logging.getLogger(__name__)

MAXIMO_PALABRAS = 20
MAXIMO_PERSONAS = 10


async def cmd_marcador(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if chat is None or chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    svc = services(context)
    config = svc.rules.get(chat.id)
    idioma = config.language if config is not None else "es"

    # Sin esto el marcador enseñaría el estado de hace un volcado.
    await svc.counters.flush()

    palabras = [
        fila for fila in await svc.counters.top_rules(chat.id, MAXIMO_PALABRAS) if fila[2] > 0
    ]
    if not palabras:
        await context.bot.send_message(chat_id=chat.id, text=t("grupo.marcador_vacio", idioma))
        return

    lineas = [t("grupo.marcador_titulo", idioma), ""]
    # Igual que el listado del panel: la palabra la escribe el admin y se guarda cruda, así
    # que un acento grave al final sobrevive a `validar_frase` y rompía /marcador entero sin
    # este escapado (revisión final §2, ronda 2).
    lineas += [
        t("grupo.marcador_linea", idioma, emoji=emoji, palabra=escape_markdown(palabra),
          cuenta=cuenta)
        for palabra, emoji, cuenta in palabras
    ]

    if config is not None and config.ranking_enabled:
        personas = await svc.counters.top_users(chat.id, MAXIMO_PERSONAS)
        if personas:
            lineas.append(t("grupo.marcador_personas", idioma))
            for posicion, (user_id, total) in enumerate(personas, start=1):
                # El nombre de pantalla lo elige cada miembro, nadie lo controla: sin
                # escapar, un `_` suelto rompe /marcador para todo el grupo (revisión
                # final, hallazgo §2).
                nombre = escape_markdown(await _nombre(context, chat.id, user_id))
                lineas.append(
                    t("grupo.marcador_persona_linea", idioma,
                      posicion=posicion, nombre=nombre, cuenta=total)
                )

    await context.bot.send_message(
        chat_id=chat.id, text="\n".join(lineas), parse_mode="Markdown"
    )


async def _nombre(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int) -> str:
    """El nombre se pide a Telegram en el momento; nunca se guarda en la base de datos."""
    try:
        miembro = await context.bot.get_chat_member(chat_id=chat_id, user_id=user_id)
        return miembro.user.full_name
    except TelegramError:
        return str(user_id)
