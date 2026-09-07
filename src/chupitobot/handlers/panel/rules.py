"""Alta, edición, borrado y reordenación de reglas desde el panel privado.

El estado conversacional vive en `context.user_data`, no en un ConversationHandler: mezclar
callbacks y mensajes dentro de uno obliga a pelearse con `per_message` y complica los tests
sin dar nada a cambio.

Toda escritura vuelve a preguntar a Telegram si quien pulsa sigue siendo administrador.
"""

from __future__ import annotations

import contextlib
import logging

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from chupitobot.container import Services, services
from chupitobot.emoji import ALLOWED_EMOJI
from chupitobot.handlers.panel.emoji_keyboard import (
    CB_CANCELAR,
    construir_teclado_emoji,
    emojis_permitidos_en,
)
from chupitobot.handlers.panel.menu import (
    CB_ANADIR,
    CB_BAJAR,
    CB_BORRAR,
    CB_EMOJI_REGLA,
    CB_SUBIR,
    mostrar_panel_grupo,
)
from chupitobot.i18n import resolve_language, t
from chupitobot.matching.normalize import normalize_phrase
from chupitobot.services.rules import (
    MAX_REGLAS_POR_GRUPO,
    DuplicatePhrase,
    EmojiNotAllowed,
    PhraseNotSingleWord,
    TooManyRules,
)

logger = logging.getLogger(__name__)

CB_EMOJI = "em:"
CB_EMOJI_DE_REGLA = "sem:"


async def on_callback_reglas(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    consulta = update.callback_query
    quien = update.effective_user
    if consulta is None or quien is None or consulta.data is None or context.user_data is None:
        return
    consulta.set_bot(context.bot)
    with contextlib.suppress(TelegramError):
        await consulta.answer()

    datos = consulta.data
    idioma = resolve_language(quien.language_code)
    svc = services(context)

    if datos == CB_CANCELAR:
        context.user_data.pop("esperando", None)
        context.user_data.pop("emoji_pendiente", None)
        return

    if datos.startswith(CB_ANADIR):
        chat_id = int(datos[len(CB_ANADIR):])
        if not await _puede(svc, chat_id, quien.id, context, idioma):
            return
        context.user_data["esperando"] = ("palabra", chat_id)
        await context.bot.send_message(
            chat_id=quien.id, text=t("panel.pide_palabra", idioma), parse_mode="Markdown"
        )
        return

    if datos.startswith(CB_EMOJI):
        await _crear_con_emoji(update, context, quien.id, idioma, int(datos[len(CB_EMOJI):]))
        return

    if datos.startswith(CB_EMOJI_DE_REGLA):
        _, rule_id_texto, indice_texto = datos.split(":")
        await _cambiar_emoji(context, quien.id, idioma, int(rule_id_texto), int(indice_texto))
        return

    if datos.startswith(CB_EMOJI_REGLA):
        rule_id = int(datos[len(CB_EMOJI_REGLA):])
        chat_id = await svc.rules.chat_de(rule_id)
        if not await _puede(svc, chat_id, quien.id, context, idioma):
            return
        permitidos = await emojis_permitidos_en(context, chat_id)
        reglas = await svc.rules.list_rules(chat_id)
        palabra = next((r.phrase for r in reglas if r.id == rule_id), str(rule_id))
        await context.bot.send_message(
            chat_id=quien.id,
            text=t("panel.pide_emoji", idioma, palabra=palabra),
            reply_markup=construir_teclado_emoji(
                permitidos, f"{CB_EMOJI_DE_REGLA}{rule_id}:", idioma
            ),
        )
        return

    for prefijo, accion in ((CB_BORRAR, "borrar"), (CB_SUBIR, "subir"), (CB_BAJAR, "bajar")):
        if datos.startswith(prefijo):
            rule_id = int(datos[len(prefijo):])
            chat_id = await svc.rules.chat_de(rule_id)
            if not await _puede(svc, chat_id, quien.id, context, idioma):
                return
            if accion == "borrar":
                svc.cooldowns.forget(rule_id)
                await svc.rules.delete_rule(rule_id)
            else:
                await svc.rules.move_rule(rule_id, -1 if accion == "subir" else 1)
            await mostrar_panel_grupo(context, quien.id, chat_id, idioma)
            return


async def on_private_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Único punto de entrada para el texto que el admin escribe en privado."""
    mensaje = update.effective_message
    quien = update.effective_user
    if (
        mensaje is None
        or quien is None
        or not mensaje.text
        or context.user_data is None
    ):
        return

    esperando = context.user_data.get("esperando")
    if esperando is None:
        return
    accion, chat_id = esperando
    idioma = resolve_language(quien.language_code)
    svc = services(context)

    if accion != "palabra":
        return
    if not await _puede(svc, chat_id, quien.id, context, idioma):
        context.user_data.pop("esperando", None)
        return

    palabra = mensaje.text.strip()
    context.user_data.pop("esperando", None)
    normalizada = normalize_phrase(palabra)
    if not normalizada or " " in normalizada:
        await context.bot.send_message(
            chat_id=quien.id, text=t("panel.error_no_una_palabra", idioma)
        )
        return
    context.user_data["emoji_pendiente"] = (chat_id, palabra)
    permitidos = await emojis_permitidos_en(context, chat_id)
    await context.bot.send_message(
        chat_id=quien.id,
        text=t("panel.pide_emoji", idioma, palabra=palabra),
        reply_markup=construir_teclado_emoji(permitidos, CB_EMOJI, idioma),
        parse_mode="Markdown",
    )


async def _crear_con_emoji(
    update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int, idioma: str, indice: int
) -> None:
    if context.user_data is None:
        return
    pendiente = context.user_data.get("emoji_pendiente")
    if pendiente is None:
        return
    chat_id, palabra = pendiente
    svc = services(context)
    if not await _puede(svc, chat_id, user_id, context, idioma):
        return
    emoji = ALLOWED_EMOJI[indice]
    try:
        await svc.rules.add_rule(chat_id, palabra, emoji)
    except PhraseNotSingleWord:
        await context.bot.send_message(
            chat_id=user_id, text=t("panel.error_no_una_palabra", idioma)
        )
        return
    except DuplicatePhrase:
        await context.bot.send_message(
            chat_id=user_id, text=t("panel.error_duplicada", idioma, palabra=palabra),
            parse_mode="Markdown",
        )
        return
    except EmojiNotAllowed:
        await context.bot.send_message(chat_id=user_id, text=t("panel.error_emoji", idioma))
        return
    except TooManyRules:
        await context.bot.send_message(
            chat_id=user_id,
            text=t("panel.error_demasiadas", idioma, maximo=MAX_REGLAS_POR_GRUPO),
        )
        return
    finally:
        context.user_data.pop("emoji_pendiente", None)

    await context.bot.send_message(
        chat_id=user_id,
        text=t("panel.regla_creada", idioma, palabra=palabra, emoji=emoji),
        parse_mode="Markdown",
    )
    await mostrar_panel_grupo(context, user_id, chat_id, idioma)


async def _cambiar_emoji(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, idioma: str, rule_id: int, indice: int
) -> None:
    svc = services(context)
    chat_id = await svc.rules.chat_de(rule_id)
    if not await _puede(svc, chat_id, user_id, context, idioma):
        return
    await svc.rules.set_emoji(rule_id, ALLOWED_EMOJI[indice])
    await mostrar_panel_grupo(context, user_id, chat_id, idioma)


async def _puede(
    svc: Services, chat_id: int, user_id: int, context: ContextTypes.DEFAULT_TYPE, idioma: str
) -> bool:
    """Verificación en vivo antes de CADA escritura. La caché no vale aquí."""
    if await svc.admins.is_admin(chat_id, user_id, fresh=True):
        return True
    await context.bot.send_message(chat_id=user_id, text=t("panel.no_eres_admin", idioma))
    return False
