# src/chupitobot/handlers/panel/menu.py
"""Vistas de lectura del panel privado."""

from __future__ import annotations

import contextlib
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import ContextTypes
from telegram.helpers import escape_markdown

from chupitobot.container import services
from chupitobot.i18n import resolve_language, t

logger = logging.getLogger(__name__)

CB_GRUPO = "grp:"
CB_LISTA = "lista"
CB_ANADIR = "add:"
CB_AJUSTES = "set:"
CB_BORRAR = "del:"
CB_SUBIR = "up:"
CB_BAJAR = "dn:"
CB_EMOJI_REGLA = "edem:"


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    quien = update.effective_user
    if chat is None or quien is None or chat.type != ChatType.PRIVATE:
        return

    idioma = resolve_language(quien.language_code)
    svc = services(context)
    args = getattr(context, "args", None) or []

    if args and args[0].startswith("g"):
        try:
            chat_id = int(args[0][1:])
        except ValueError:
            chat_id = 0
        if chat_id and await svc.admins.is_admin(chat_id, quien.id):
            await svc.admins.link(chat_id, quien.id)
            await mostrar_panel_grupo(context, quien.id, chat_id, idioma)
            return
        await context.bot.send_message(chat_id=quien.id, text=t("panel.no_eres_admin", idioma))
        return

    grupos = await svc.admins.groups_for(quien.id)
    if not grupos:
        await context.bot.send_message(
            chat_id=quien.id, text=t("start.bienvenida", idioma), parse_mode="Markdown"
        )
        return
    await mostrar_lista_grupos(context, quien.id, idioma)


async def mostrar_lista_grupos(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, idioma: str
) -> None:
    svc = services(context)
    grupos = await svc.admins.groups_for(user_id)
    if not grupos:
        await context.bot.send_message(chat_id=user_id, text=t("start.sin_grupos", idioma))
        return
    teclado = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(grupo.title or str(grupo.chat_id),
                                  callback_data=f"{CB_GRUPO}{grupo.chat_id}")]
            for grupo in grupos
        ]
    )
    await context.bot.send_message(
        chat_id=user_id, text=t("panel.elige_grupo", idioma), reply_markup=teclado
    )


async def mostrar_panel_grupo(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, chat_id: int, idioma: str
) -> None:
    svc = services(context)
    reglas = await svc.rules.list_rules(chat_id)
    grupos = {g.chat_id: g for g in await svc.admins.groups_for(user_id)}
    titulo = grupos[chat_id].title if chat_id in grupos else str(chat_id)

    if reglas:
        lineas = []
        for posicion, regla in enumerate(reglas, start=1):
            clave = "panel.regla_linea" if regla.enabled else "panel.regla_desactivada_linea"
            # La palabra la escribe el admin y se guarda cruda (`add_rule` no la normaliza
            # antes de guardarla): un acento grave al final sobrevive a `validar_frase` y
            # rompía el listado entero al interpolarse sin escapar dentro de un mensaje
            # parse_mode="Markdown" (revisión final §2, ronda 2).
            lineas.append(
                t(clave, idioma, posicion=posicion, palabra=escape_markdown(regla.phrase),
                  emoji=regla.emoji, cuenta=regla.hit_count)
            )
        cuerpo = "\n".join(lineas)
    else:
        cuerpo = t("panel.sin_reglas", idioma)

    filas: list[list[InlineKeyboardButton]] = []
    for regla in reglas:
        filas.append([
            InlineKeyboardButton(f"{regla.emoji} {regla.phrase}",
                                 callback_data=f"{CB_EMOJI_REGLA}{regla.id}"),
            InlineKeyboardButton(t("panel.boton_subir", idioma),
                                 callback_data=f"{CB_SUBIR}{regla.id}"),
            InlineKeyboardButton(t("panel.boton_bajar", idioma),
                                 callback_data=f"{CB_BAJAR}{regla.id}"),
            InlineKeyboardButton(t("panel.boton_borrar", idioma),
                                 callback_data=f"{CB_BORRAR}{regla.id}"),
        ])
    filas.append([
        InlineKeyboardButton(t("panel.boton_anadir", idioma),
                             callback_data=f"{CB_ANADIR}{chat_id}"),
        InlineKeyboardButton(t("panel.boton_ajustes", idioma),
                             callback_data=f"{CB_AJUSTES}{chat_id}"),
    ])
    filas.append([InlineKeyboardButton(t("panel.boton_volver", idioma), callback_data=CB_LISTA)])

    await context.bot.send_message(
        chat_id=user_id,
        # El título del grupo lo pone quien sea en Telegram, nadie lo controla: un `_`, un
        # `*` o un `[` sin cerrar convierte el envío en "Can't parse entities" y deja el
        # panel entero inconfigurable (revisión final, hallazgo §2).
        text=t("panel.grupo_titulo", idioma, titulo=escape_markdown(titulo), reglas=cuerpo),
        reply_markup=InlineKeyboardMarkup(filas),
        parse_mode="Markdown",
    )


async def on_callback_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    consulta = update.callback_query
    quien = update.effective_user
    if consulta is None or quien is None or consulta.data is None:
        return
    with contextlib.suppress(TelegramError):
        await consulta.answer()

    idioma = resolve_language(quien.language_code)
    if consulta.data == CB_LISTA:
        await mostrar_lista_grupos(context, quien.id, idioma)
        return
    if consulta.data.startswith(CB_GRUPO):
        chat_id = int(consulta.data[len(CB_GRUPO):])
        svc = services(context)
        if not await svc.admins.is_admin(chat_id, quien.id):
            await context.bot.send_message(chat_id=quien.id, text=t("panel.no_eres_admin", idioma))
            return
        await mostrar_panel_grupo(context, quien.id, chat_id, idioma)
