"""Ajustes por grupo: espera entre reacciones, idioma, ranking y borrado total."""

from __future__ import annotations

import contextlib
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes
from telegram.helpers import escape_markdown

from chupitobot.container import services
from chupitobot.handlers.panel.menu import CB_AJUSTES, CB_GRUPO
from chupitobot.i18n import IDIOMAS, resolve_language, t

logger = logging.getLogger(__name__)

CB_COOLDOWN = "cd:"
CB_IDIOMA = "lang:"
CB_RANKING = "rank:"
CB_BORRADO = "wipe:"

# Valores especiales de CB_RANKING/CB_BORRADO que piden confirmación en vez de actuar.
# No son datos de negocio, así que no comparten espacio con "0"/"1"/"si"/"no".
_CONFIRMAR = "confirmar"

COOLDOWNS_OFRECIDOS = (0, 30, 60, 300)


async def on_callback_ajustes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    consulta = update.callback_query
    quien = update.effective_user
    if consulta is None or quien is None or consulta.data is None:
        return
    with contextlib.suppress(TelegramError):
        await consulta.answer()

    datos = consulta.data
    idioma = resolve_language(quien.language_code)
    svc = services(context)

    if datos.startswith(CB_AJUSTES):
        chat_id = int(datos[len(CB_AJUSTES):])
        if not await _puede(context, chat_id, quien.id, idioma):
            return
        await _mostrar_ajustes(context, quien.id, chat_id, idioma)
        return

    prefijo = next(
        (p for p in (CB_COOLDOWN, CB_IDIOMA, CB_RANKING, CB_BORRADO) if datos.startswith(p)),
        None,
    )
    if prefijo is None:
        return

    _, chat_id_texto, valor = datos.split(":")
    chat_id = int(chat_id_texto)
    if not await _puede(context, chat_id, quien.id, idioma):
        return

    if prefijo == CB_COOLDOWN:
        await svc.rules.set_cooldown(chat_id, int(valor))
    elif prefijo == CB_IDIOMA:
        await svc.rules.set_language(chat_id, valor)
    elif prefijo == CB_RANKING:
        if valor == _CONFIRMAR:
            # Activar el ranking es la única recogida de dato personal opcional del sistema:
            # pasa primero por una pantalla de consentimiento. Desactivarlo no la necesita,
            # así que ese camino ("0") sigue siendo directo.
            await _mostrar_confirmar_ranking(context, quien.id, chat_id, idioma)
            return
        await _cambiar_ranking(context, chat_id, valor == "1")
    elif prefijo == CB_BORRADO:
        if valor == _CONFIRMAR:
            await _mostrar_confirmar_borrado(context, quien.id, chat_id, idioma)
            return
        if valor != "si":
            await _mostrar_ajustes(context, quien.id, chat_id, idioma)
            return
        await svc.rules.delete_group(chat_id)
        await context.bot.send_message(chat_id=quien.id, text=t("ajustes.borrado_hecho", idioma))
        return

    await _mostrar_ajustes(context, quien.id, chat_id, idioma)


async def _cambiar_ranking(
    context: ContextTypes.DEFAULT_TYPE, chat_id: int, activado: bool
) -> None:
    svc = services(context)
    if not activado:
        # Antes del borrado, no después: si no, lo que se registró en los últimos segundos
        # sigue en memoria y el siguiente volcado reinserta filas de un grupo cuyo ranking
        # se acaba de apagar. Ver revisión final, hallazgo crítico §1.
        svc.counters.descartar_de_grupo(chat_id)
    await svc.rules.set_ranking(chat_id, activado)
    config = svc.rules.get(chat_id)
    idioma_grupo = config.language if config is not None else "es"
    clave = (
        "grupo.aviso_ranking_activado" if activado else "grupo.aviso_ranking_desactivado"
    )
    try:
        # Avisar en el grupo no es cortesía: es el requisito de transparencia del spec §8.
        await context.bot.send_message(chat_id=chat_id, text=t(clave, idioma_grupo))
    except TelegramError as error:
        logger.warning(
            "No se pudo avisar del ranking en %s: %s", chat_id, type(error).__name__
        )


async def _mostrar_ajustes(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, chat_id: int, idioma: str
) -> None:
    svc = services(context)
    config = svc.rules.get(chat_id)
    if config is None:
        return
    grupos = {g.chat_id: g for g in await svc.admins.groups_for(user_id)}
    titulo = grupos[chat_id].title if chat_id in grupos else str(chat_id)

    filas = [
        [InlineKeyboardButton(
            t("ajustes.cooldown", idioma, segundos=segundos),
            callback_data=f"{CB_COOLDOWN}{chat_id}:{segundos}",
        )]
        for segundos in COOLDOWNS_OFRECIDOS
    ]
    filas.append([
        InlineKeyboardButton(
            t("ajustes.idioma", idioma, idioma=codigo),
            callback_data=f"{CB_IDIOMA}{chat_id}:{codigo}",
        )
        for codigo in IDIOMAS
    ])
    clave_ranking = (
        "ajustes.ranking_estado_on" if config.ranking_enabled else "ajustes.ranking_estado_off"
    )
    # Apagar es directo ("0"); encender pasa por la pantalla de consentimiento porque es la
    # única recogida de dato personal opcional del sistema.
    valor_ranking = "0" if config.ranking_enabled else _CONFIRMAR
    filas.append([InlineKeyboardButton(
        t(clave_ranking, idioma),
        callback_data=f"{CB_RANKING}{chat_id}:{valor_ranking}",
    )])
    filas.append([InlineKeyboardButton(
        t("ajustes.borrar_datos", idioma), callback_data=f"{CB_BORRADO}{chat_id}:{_CONFIRMAR}"
    )])
    filas.append([InlineKeyboardButton(
        t("panel.boton_volver", idioma), callback_data=f"{CB_GRUPO}{chat_id}"
    )])

    await context.bot.send_message(
        chat_id=user_id,
        # Mismo motivo que en panel/menu.py: el título del grupo no lo controla nadie del
        # bot, y sin escapar rompe el envío entero (revisión final, hallazgo §2).
        text=t("ajustes.titulo", idioma, titulo=escape_markdown(titulo)),
        reply_markup=InlineKeyboardMarkup(filas),
        parse_mode="Markdown",
    )


async def _mostrar_confirmar_borrado(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, chat_id: int, idioma: str
) -> None:
    """Pantalla intermedia: sin ella, un solo toque borraba reglas, contadores y ranking sin
    vuelta atrás (revisión final, hallazgo §3).
    """
    teclado = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            t("ajustes.boton_si", idioma), callback_data=f"{CB_BORRADO}{chat_id}:si"
        ),
        InlineKeyboardButton(
            t("ajustes.boton_no", idioma), callback_data=f"{CB_BORRADO}{chat_id}:no"
        ),
    ]])
    await context.bot.send_message(
        chat_id=user_id, text=t("ajustes.borrar_confirma", idioma), reply_markup=teclado
    )


async def _mostrar_confirmar_ranking(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, chat_id: int, idioma: str
) -> None:
    """Pantalla de consentimiento antes de activar el ranking por persona: es la única
    recogida de dato personal opcional del sistema (revisión final, hallazgo §3).

    El botón "No" vuelve a ajustes por `CB_AJUSTES`, no por `CB_RANKING:...:0`: el ranking
    nunca llegó a activarse, así que no hay nada que desactivar ni que anunciar en el grupo.
    """
    teclado = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            t("ajustes.boton_si", idioma), callback_data=f"{CB_RANKING}{chat_id}:1"
        ),
        InlineKeyboardButton(
            t("ajustes.boton_no", idioma), callback_data=f"{CB_AJUSTES}{chat_id}"
        ),
    ]])
    await context.bot.send_message(
        # `ajustes.ranking_aviso_activar` lleva "*cada persona*" en negrita a propósito: es
        # un mensaje de consentimiento sobre datos personales, y sin parse_mode los asteriscos
        # se veían en crudo. No interpola nada, así que no hace falta escapar (re-revisión).
        chat_id=user_id,
        text=t("ajustes.ranking_aviso_activar", idioma),
        reply_markup=teclado,
        parse_mode="Markdown",
    )


async def _puede(
    context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int, idioma: str
) -> bool:
    svc = services(context)
    if await svc.admins.is_admin(chat_id, user_id, fresh=True):
        return True
    await context.bot.send_message(chat_id=user_id, text=t("panel.no_eres_admin", idioma))
    return False
