"""Comandos sueltos: /help, /privacy, /olvidame."""

from __future__ import annotations

import logging

from sqlalchemy import delete, select
from telegram import Update
from telegram.ext import ContextTypes

from chupitobot.container import services
from chupitobot.db.models import UserHit
from chupitobot.i18n import resolve_language, t

logger = logging.getLogger(__name__)

REPOSITORIO = "github.com/garridinsi/chupitobot"


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    quien = update.effective_user
    chat = update.effective_chat
    if quien is None or chat is None:
        return
    await context.bot.send_message(
        chat_id=chat.id,
        text=t("help.texto", resolve_language(quien.language_code)),
        parse_mode="Markdown",
    )


async def cmd_privacy(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    quien = update.effective_user
    chat = update.effective_chat
    if quien is None or chat is None:
        return
    svc = services(context)
    await context.bot.send_message(
        chat_id=chat.id,
        text=t(
            "privacidad.texto",
            resolve_language(quien.language_code),
            dias=svc.settings.retention_days,
            repo=REPOSITORIO,
        ),
        parse_mode="Markdown",
    )


async def cmd_olvidame(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Borra el recuento personal de quien lo pide, en el grupo donde lo pide."""
    quien = update.effective_user
    chat = update.effective_chat
    if quien is None or chat is None:
        return
    idioma = resolve_language(quien.language_code)
    svc = services(context)

    # Antes del borrado, no después: /olvidame se suele pedir justo tras verse en
    # /marcador, que es exactamente cuando el acumulador en memoria todavía tiene la
    # cuenta de los últimos segundos. Sin esto, el siguiente volcado la resucita.
    # Ver revisión final, hallazgo crítico §1.
    svc.counters.descartar_de_persona(chat.id, quien.id)

    async with svc.counters.session_factory() as session:
        tenia = await session.scalar(
            select(UserHit.user_id)
            .where(UserHit.chat_id == chat.id, UserHit.user_id == quien.id)
            .limit(1)
        )
        if tenia is not None:
            await session.execute(
                delete(UserHit).where(UserHit.chat_id == chat.id, UserHit.user_id == quien.id)
            )
            await session.commit()

    clave = "grupo.olvidado" if tenia is not None else "grupo.olvidado_nada"
    await context.bot.send_message(chat_id=chat.id, text=t(clave, idioma))
