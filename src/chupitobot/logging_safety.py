"""La única cosa que impide que el contenido de los chats acabe en disco.

Con el privacy mode desactivado el proceso recibe todos los mensajes de todos los grupos.
La promesa de no persistencia no se sostiene sola: se impone aquí y se prueba en
tests/test_logging_safety.py y tests/handlers/test_group_privacidad.py.

Tres capas:
  1. ruff G004 prohíbe f-strings en llamadas al logger, así que todo lo que se registra
     llega como argumento inspeccionable en lugar de como cadena ya formateada.
  2. NoChatContentFilter rechaza cualquier registro que arrastre un Update o un Message.
  3. error_handler formatea la excepción sin volcar el update, que es la vía más habitual
     por la que texto de chats acaba en un fichero de log.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from telegram import Message, Update

if TYPE_CHECKING:
    from telegram.ext import ContextTypes

    from chupitobot.config import Settings

_PROHIBIDO = (Update, Message)

logger = logging.getLogger(__name__)


class NoChatContentFilter(logging.Filter):
    """Descarta registros que contengan objetos con texto de chats."""

    def filter(self, record: logging.LogRecord) -> bool:
        candidatos: list[object] = [record.msg]
        args = record.args
        if isinstance(args, dict):
            candidatos.extend(args.values())
        elif isinstance(args, tuple):
            candidatos.extend(args)
        return not any(isinstance(valor, _PROHIBIDO) for valor in candidatos)


def configure_logging(settings: Settings) -> None:
    """Configura el logging raíz con el filtro puesto en todos los handlers."""
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
    )
    filtro = NoChatContentFilter()
    for handler in logging.getLogger().handlers:
        handler.addFilter(filtro)

    # Estas dos librerías registran updates y URLs completas en DEBUG.
    logging.getLogger("telegram").setLevel(logging.WARNING)
    logging.getLogger("telegram.ext").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Registra el fallo sin decir una palabra de lo que contenía el update."""
    chat_id = getattr(getattr(update, "effective_chat", None), "id", None)
    logger.error(
        "Excepción en el handler (chat_id=%s): %s: %s",
        chat_id,
        type(context.error).__name__,
        context.error,
    )
