"""La ruta caliente.

El texto del mensaje entra en memoria, se normaliza, se compara y se descarta en esta misma
función. No se guarda, no se reenvía y no se registra. Ninguna línea de este módulo puede
pasar `message`, `update` ni `texto` a un logger.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from chupitobot.container import Services, services
from chupitobot.db.models import Group
from chupitobot.i18n import t
from chupitobot.matching.cooldown import pick_reaction
from chupitobot.matching.matcher import CompiledRule
from chupitobot.matching.normalize import normalize_tokens
from chupitobot.services.rules import GroupConfig

logger = logging.getLogger(__name__)

MOTIVO_EMOJI_RECHAZADO = "emoji_no_permitido_en_el_grupo"


async def on_group_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    mensaje = update.effective_message
    if mensaje is None:
        return
    texto = mensaje.text or mensaje.caption
    if not texto:
        return
    autor = mensaje.from_user
    if autor is None or autor.is_bot:
        return

    chat_id = mensaje.chat_id
    svc = services(context)
    config = svc.rules.get(chat_id)
    if config is None or not config.index:
        return

    coincidencias = config.index.match(normalize_tokens(texto))
    if not coincidencias:
        return

    svc.counters.record(
        chat_id,
        [regla.rule_id for regla in coincidencias],
        user_id=autor.id if config.ranking_enabled else None,
    )

    elegida = pick_reaction(coincidencias, svc.cooldowns)
    if elegida is None:
        return

    try:
        await context.bot.set_message_reaction(
            chat_id=chat_id, message_id=mensaje.message_id, reaction=elegida.emoji
        )
    except BadRequest as error:
        await _reaccion_rechazada(context, config, elegida, error)
        return
    except TelegramError as error:
        logger.warning(
            "No se pudo reaccionar (chat_id=%s, rule_id=%s): %s",
            chat_id, elegida.rule_id, type(error).__name__,
        )
        return

    svc.cooldowns.mark(elegida)


async def _reaccion_rechazada(
    context: ContextTypes.DEFAULT_TYPE,
    config: GroupConfig,
    regla: CompiledRule,
    error: BadRequest,
) -> None:
    """Distingue 'este emoji no vale aquí' de cualquier otro fallo pasajero.

    Se mira el texto del error en lugar de un código porque Telegram no publica códigos
    estables para esto. El mensaje de error de la API no contiene texto de chats, así que
    registrarlo es seguro.
    """
    if "reaction" not in str(error).lower():
        logger.warning(
            "Fallo al reaccionar (chat_id=%s, rule_id=%s): %s",
            config.chat_id, regla.rule_id, error,
        )
        return

    svc = services(context)
    await svc.rules.disable_rule(regla.rule_id, MOTIVO_EMOJI_RECHAZADO)
    logger.info(
        "Regla desactivada por emoji no permitido (chat_id=%s, rule_id=%s)",
        config.chat_id, regla.rule_id,
    )

    reglas = await svc.rules.list_rules(config.chat_id)
    palabra = next((r.phrase for r in reglas if r.id == regla.rule_id), "?")
    grupo_titulo = await _titulo(svc, config.chat_id)
    aviso = t(
        "aviso.regla_desactivada",
        config.language,
        palabra=palabra,
        titulo=grupo_titulo,
        motivo=t("panel.emoji_no_permitido_en_el_grupo", config.language),
    )
    for user_id in await svc.admins.linked_admins(config.chat_id):
        try:
            await context.bot.send_message(chat_id=user_id, text=aviso, parse_mode="Markdown")
        except TelegramError:
            logger.info("No se pudo avisar al admin %s", user_id)


async def _titulo(svc: Services, chat_id: int) -> str:
    async with svc.rules.session_factory() as session:
        grupo = await session.get(Group, chat_id)
        return grupo.title if grupo is not None else str(chat_id)
