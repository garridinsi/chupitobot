"""La ruta caliente.

El texto del mensaje entra en memoria, se normaliza, se compara y se descarta en esta misma
función. No se guarda, no se reenvía y no se registra. Ninguna línea de este módulo puede
pasar `message`, `update` ni `texto` a un logger.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.error import BadRequest, RetryAfter, TelegramError
from telegram.ext import ContextTypes

from chupitobot.container import services
from chupitobot.i18n import t
from chupitobot.matching.cooldown import pick_reaction
from chupitobot.matching.matcher import CompiledRule
from chupitobot.matching.normalize import normalize_tokens
from chupitobot.services.rules import GroupConfig

logger = logging.getLogger(__name__)

MOTIVO_EMOJI_RECHAZADO = "emoji_no_permitido_en_el_grupo"

# Marcadores de que Telegram ha rechazado el emoji en sí: esto sí es motivo para desactivar
# la regla para siempre y avisar al admin.
_MOTIVOS_DE_EMOJI_PROHIBIDO = (
    "reaction_invalid",
    "reaction is not allowed",
    "not allowed in the chat",
)
# Marcadores de que el rechazo no tiene nada que ver con el emoji elegido, sino con el
# propio mensaje (p. ej. ya acumula el máximo de reacciones distintas entre los miembros,
# que es justo lo que pasa cuando el bot está funcionando bien). Se comprueban primero y
# ganan a los de arriba porque "REACTIONS_TOO_MANY" contiene la subcadena "reaction".
_NO_ES_CULPA_DE_LA_REGLA = ("too_many", "too many")


def _emoji_rechazado_por_el_grupo(error: BadRequest) -> bool:
    """Distingue «este emoji está prohibido aquí» de «este mensaje ya no admite más».

    La diferencia importa porque lo primero desactiva la regla para siempre y lo segundo es
    transitorio y ocurre precisamente cuando el bot está funcionando bien: un mensaje muy
    coreado agota el cupo de reacciones distintas de Telegram entre todos los miembros, no
    solo las del bot.
    """
    mensaje = str(error).lower()
    if any(marca in mensaje for marca in _NO_ES_CULPA_DE_LA_REGLA):
        return False
    return any(marca in mensaje for marca in _MOTIVOS_DE_EMOJI_PROHIBIDO)


async def on_group_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    mensaje = update.effective_message
    if mensaje is None:
        return
    es_edicion = update.edited_message is not None
    texto = mensaje.text or mensaje.caption
    if not texto:
        return
    autor = mensaje.from_user
    if autor is None or autor.is_bot:
        return

    chat_id = mensaje.chat_id
    svc = services(context)
    # D9: una edición solo cuenta si el mensaje aún no había acertado.
    if es_edicion and svc.counted.ya_conto(chat_id, mensaje.message_id):
        return
    config = svc.rules.get(chat_id)
    if config is None or not config.index:
        return

    coincidencias = config.index.match(normalize_tokens(texto))
    if not coincidencias:
        return

    svc.counted.marcar(chat_id, mensaje.message_id)
    svc.counters.record(
        chat_id,
        [regla.rule_id for regla in coincidencias],
        user_id=autor.id if config.ranking_enabled else None,
    )

    elegida = pick_reaction(coincidencias, svc.cooldowns, autor.id)
    if elegida is None:
        return

    try:
        await context.bot.set_message_reaction(
            chat_id=chat_id, message_id=mensaje.message_id, reaction=elegida.emoji
        )
    except BadRequest as error:
        await _reaccion_rechazada(context, config, elegida, error)
        return
    except RetryAfter as error:
        # AIORateLimiter ya espacia las llamadas (30/s global, 20/min por grupo) y reintenta
        # hasta 3 veces solo (ver app.py, MAX_REINTENTOS_LIMITADOR). Que un RetryAfter llegue
        # hasta aquí de todos modos no es ruido: significa que ni el espaciado ni los
        # reintentos han bastado, es decir, un grupo excepcionalmente activo. Se sigue
        # descartando esta reacción concreta, pero el aviso debe ser interpretable como tal,
        # no confundirse con el genérico de cualquier otro TelegramError.
        logger.warning(
            "Límite de ritmo de Telegram agotado pese al limitador y los reintentos "
            "(chat_id=%s, rule_id=%s, retry_after=%s): %s",
            chat_id, elegida.rule_id, error.retry_after, type(error).__name__,
        )
        return
    except TelegramError as error:
        logger.warning(
            "No se pudo reaccionar (chat_id=%s, rule_id=%s): %s",
            chat_id, elegida.rule_id, type(error).__name__,
        )
        return

    svc.cooldowns.mark(elegida, autor.id)


async def _reaccion_rechazada(
    context: ContextTypes.DEFAULT_TYPE,
    config: GroupConfig,
    regla: CompiledRule,
    error: BadRequest,
) -> None:
    """Desactiva la regla solo si el rechazo es por el emoji en sí, nunca por el mensaje."""
    if not _emoji_rechazado_por_el_grupo(error):
        # El texto lo redacta Telegram y nunca lleva contenido de chat, igual que en
        # `logging_safety.error_handler`: sin él, un marcador nuevo es imposible de detectar
        # a partir de lo que se registra hoy (ROADMAP: "vigilar los logger.warning en
        # producción y ampliar los marcadores"; revisión final §5).
        logger.warning(
            "Fallo al reaccionar (chat_id=%s, rule_id=%s): %s: %s",
            config.chat_id, regla.rule_id, type(error).__name__, error,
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
    aviso = t(
        "aviso.regla_desactivada",
        config.language,
        palabra=palabra,
        titulo=config.title,
        motivo=t("panel.emoji_no_permitido_en_el_grupo", config.language),
    )
    for user_id in await svc.admins.linked_admins(config.chat_id):
        try:
            # Texto plano a propósito: `palabra` la escribe el admin y `titulo` es el título
            # del grupo en Telegram, que nadie controla. Cualquiera de los dos puede llevar
            # un `_`, un `*` o un `[` sin cerrar; con parse_mode="Markdown" eso convierte el
            # aviso en un "Can't parse entities" que este mismo except se traga en silencio,
            # y el admin nunca se entera de que su regla se desactivó.
            await context.bot.send_message(chat_id=user_id, text=aviso)
        except TelegramError as error:
            logger.info(
                "No se pudo avisar al admin (chat_id=%s, user_id=%s): %s",
                config.chat_id, user_id, type(error).__name__,
            )
